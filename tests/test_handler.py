import json
from datetime import UTC, datetime, timedelta

import boto3
import pytest
from moto import mock_aws

from netdiag_monitor import handler
from netdiag_monitor.adapters import HttpResponse, TlsInfo
from netdiag_monitor.config import ConfigError

TARGETS = json.dumps(
    [
        {"name": "example-dns", "type": "dns", "host": "example.com"},
        {"name": "example-http", "type": "http", "url": "https://example.com/"},
    ]
)


def ticking_clock():
    state = {"t": 0.0}

    def clock():
        state["t"] += 0.01
        return state["t"]

    return clock


def failing_resolver(host, timeout):
    raise OSError("Name or service not known")


@mock_aws
def test_run_checa_publica_e_loga():
    cloudwatch = boto3.client("cloudwatch", region_name="us-east-1")
    lines = []

    summary = handler.run(
        {"TARGETS_JSON": TARGETS},
        cloudwatch=cloudwatch,
        resolver=failing_resolver,
        http_get=lambda url, timeout: HttpResponse(200),
        clock=ticking_clock(),
        write=lines.append,
    )

    assert summary["total"] == 2
    assert summary["failed"] == 1
    assert summary["failed_targets"] == ["example-dns"]
    events = [json.loads(line) for line in lines]
    assert [e["event"] for e in events] == ["check", "check", "summary"]
    metrics = cloudwatch.list_metrics(Namespace="NetDiagMonitor")["Metrics"]
    assert {m["MetricName"] for m in metrics} == {"CheckSuccess", "CheckLatency", "FailedTargets"}


@mock_aws
def test_alvo_tcp_de_ponta_a_ponta():
    cloudwatch = boto3.client("cloudwatch", region_name="us-east-1")
    lines = []
    calls = []

    summary = handler.run(
        {
            "TARGETS_JSON": json.dumps(
                [{"name": "t", "type": "tcp", "host": "example.com", "port": 443}]
            )
        },
        cloudwatch=cloudwatch,
        tcp_connect=lambda host, port, timeout: calls.append((host, port, timeout)),
        clock=ticking_clock(),
        write=lines.append,
    )

    assert calls == [("example.com", 443, 3.0)]
    assert summary["failed"] == 0
    assert summary["results"][0]["port"] == 443
    metrics = cloudwatch.list_metrics(Namespace="NetDiagMonitor")["Metrics"]
    assert {m["MetricName"] for m in metrics} == {"CheckSuccess", "TcpConnectTime", "FailedTargets"}


@mock_aws
def test_alvo_tls_de_ponta_a_ponta():
    cloudwatch = boto3.client("cloudwatch", region_name="us-east-1")
    calls = []

    def tls_handshake(host, port, timeout):
        calls.append((host, port, timeout))
        return TlsInfo(not_after=datetime.now(UTC) + timedelta(days=60))

    summary = handler.run(
        {"TARGETS_JSON": json.dumps([{"name": "cert", "type": "tls", "host": "example.com"}])},
        cloudwatch=cloudwatch,
        tls_handshake=tls_handshake,
        clock=ticking_clock(),
        write=[].append,
    )

    assert calls == [("example.com", 443, 3.0)]
    assert summary["failed"] == 0
    assert 59.9 < summary["results"][0]["days_to_expiry"] <= 60
    metrics = cloudwatch.list_metrics(Namespace="NetDiagMonitor")["Metrics"]
    assert {m["MetricName"] for m in metrics} == {
        "CheckSuccess",
        "CheckLatency",
        "TlsCertDaysToExpiry",
        "FailedTargets",
    }


@mock_aws
def test_namespace_configuravel():
    cloudwatch = boto3.client("cloudwatch", region_name="us-east-1")

    handler.run(
        {"TARGETS_JSON": TARGETS, "METRIC_NAMESPACE": "Outro"},
        cloudwatch=cloudwatch,
        resolver=lambda h, t: ["192.0.2.10"],
        http_get=lambda url, timeout: HttpResponse(200),
        clock=ticking_clock(),
        write=lambda line: None,
    )

    assert cloudwatch.list_metrics(Namespace="Outro")["Metrics"]


def test_configuracao_invalida_loga_erro_e_falha_a_invocacao():
    lines = []

    with pytest.raises(ConfigError):
        handler.run({"TARGETS_JSON": "[]"}, cloudwatch=object(), write=lines.append)

    event = json.loads(lines[-1])
    assert event["level"] == "ERROR"
    assert event["event"] == "config_error"


def test_sem_variavel_de_alvos_falha():
    with pytest.raises(ConfigError, match="TARGETS_JSON"):
        handler.run({}, cloudwatch=object(), write=lambda line: None)


def test_lambda_handler_usa_dependencias_reais(monkeypatch):
    captured = {}

    def fake_run(environ, **kwargs):
        captured["environ"] = environ
        return {"total": 0}

    monkeypatch.setattr(handler, "run", fake_run)
    monkeypatch.setenv("TARGETS_JSON", TARGETS)

    assert handler.lambda_handler({"source": "aws.events"}, None) == {"total": 0}
    assert captured["environ"]["TARGETS_JSON"] == TARGETS
