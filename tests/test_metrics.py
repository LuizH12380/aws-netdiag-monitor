from datetime import UTC, datetime, timedelta

import boto3
import pytest
from moto import mock_aws

from netdiag_monitor.checks import CheckResult
from netdiag_monitor.metrics import NAMESPACE, build_metric_data, publish_metrics

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
OK = CheckResult(target="example-http", type="http", ok=True, latency_ms=50.0)
FAIL = CheckResult(target="example-dns", type="dns", ok=False, error="timeout")


def test_um_sucesso_e_uma_falha():
    data = build_metric_data([OK, FAIL], timestamp=NOW)

    def find(name, target=None):
        dims = [] if target is None else [{"Name": "Target", "Value": target}]
        return [d for d in data if d["MetricName"] == name and d["Dimensions"] == dims]

    assert find("CheckSuccess", "example-http")[0]["Value"] == 1
    assert find("CheckLatency", "example-http")[0]["Value"] == 50.0
    assert find("CheckLatency", "example-http")[0]["Unit"] == "Milliseconds"
    assert find("CheckSuccess", "example-dns")[0]["Value"] == 0
    assert find("CheckLatency", "example-dns") == []
    assert find("FailedTargets")[0]["Value"] == 1
    assert find("FailedTargets")[0]["Unit"] == "Count"
    assert len(data) == 4
    assert all(d["Timestamp"] == NOW for d in data)


def test_alvo_tcp_publica_tcp_connect_time_e_nao_check_latency():
    tcp_ok = CheckResult(target="example-tcp", type="tcp", ok=True, latency_ms=15.0)
    tcp_fail = CheckResult(target="db-tcp", type="tcp", ok=False, error="timeout")

    data = build_metric_data([tcp_ok, tcp_fail], timestamp=NOW)

    by_target = {}
    for point in data:
        target = point["Dimensions"][0]["Value"] if point["Dimensions"] else None
        by_target.setdefault(target, {})[point["MetricName"]] = point
    assert set(by_target["example-tcp"]) == {"CheckSuccess", "TcpConnectTime"}
    assert by_target["example-tcp"]["TcpConnectTime"]["Value"] == 15.0
    assert by_target["example-tcp"]["TcpConnectTime"]["Unit"] == "Milliseconds"
    assert set(by_target["db-tcp"]) == {"CheckSuccess"}
    assert by_target[None]["FailedTargets"]["Value"] == 1


def test_alvo_tls_publica_latencia_e_dias_ate_o_vencimento():
    tls_ok = CheckResult(
        target="example-cert",
        type="tls",
        ok=True,
        latency_ms=40.0,
        detail={"port": 443, "days_to_expiry": 30.5},
    )
    tls_fail = CheckResult(
        target="expired-cert", type="tls", ok=False, error="certificate has expired"
    )

    data = build_metric_data([tls_ok, tls_fail], timestamp=NOW)

    by_target = {}
    for point in data:
        target = point["Dimensions"][0]["Value"] if point["Dimensions"] else None
        by_target.setdefault(target, {})[point["MetricName"]] = point
    assert set(by_target["example-cert"]) == {
        "CheckSuccess",
        "CheckLatency",
        "TlsCertDaysToExpiry",
    }
    assert by_target["example-cert"]["CheckLatency"]["Value"] == 40.0
    assert by_target["example-cert"]["TlsCertDaysToExpiry"]["Value"] == 30.5
    assert by_target["example-cert"]["TlsCertDaysToExpiry"]["Unit"] == "None"
    assert set(by_target["expired-cert"]) == {"CheckSuccess"}


def test_namespace_padrao():
    assert NAMESPACE == "NetDiagMonitor"


class RecordingClient:
    def __init__(self):
        self.calls = []

    def put_metric_data(self, **kwargs):
        self.calls.append(kwargs)


def test_muitos_alvos_sao_enviados_em_lotes_de_20():
    results = [CheckResult(target=f"t{i}", type="dns", ok=True, latency_ms=1.0) for i in range(15)]
    data = build_metric_data(results, timestamp=NOW)  # 15*2 + 1 = 31 pontos
    client = RecordingClient()

    calls = publish_metrics(client, data, namespace="Teste")

    assert calls == 2
    assert [len(c["MetricData"]) for c in client.calls] == [20, 11]
    assert all(c["Namespace"] == "Teste" for c in client.calls)


def test_sem_pontos_nao_chama_api():
    client = RecordingClient()

    assert publish_metrics(client, []) == 0
    assert client.calls == []


def test_erro_da_api_nao_e_engolido():
    class Broken:
        def put_metric_data(self, **kwargs):
            raise RuntimeError("AccessDenied")

    with pytest.raises(RuntimeError):
        publish_metrics(Broken(), build_metric_data([OK], timestamp=NOW))


@mock_aws
def test_publica_no_cloudwatch_moto():
    client = boto3.client("cloudwatch", region_name="us-east-1")
    now = datetime.now(UTC)

    publish_metrics(client, build_metric_data([OK, FAIL], timestamp=now))

    stats = client.get_metric_statistics(
        Namespace=NAMESPACE,
        MetricName="CheckSuccess",
        Dimensions=[{"Name": "Target", "Value": "example-dns"}],
        StartTime=now - timedelta(minutes=5),
        EndTime=now + timedelta(minutes=5),
        Period=60,
        Statistics=["Minimum"],
    )
    assert [p["Minimum"] for p in stats["Datapoints"]] == [0.0]
    names = {m["MetricName"] for m in client.list_metrics(Namespace=NAMESPACE)["Metrics"]}
    assert names == {"CheckSuccess", "CheckLatency", "FailedTargets"}
