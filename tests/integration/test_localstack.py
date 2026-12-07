"""Integração ponta a ponta na LocalStack: terraform apply → invocar a Lambda → conferir
métricas, logs, alarmes, dashboard e agendamento → terraform destroy.

Requisitos: LocalStack 4.9 com acesso ao socket do Docker e ``terraform`` no PATH.
Rode com ``LOCALSTACK_ENDPOINT=http://localhost:4566 uv run pytest -m integration``.

Nenhum alvo usa a internet: ``localhost`` (DNS via /etc/hosts do container da Lambda) e
``192.0.2.1`` (TEST-NET-1, não roteável) para provocar uma falha determinística.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import boto3
import pytest
from botocore.config import Config

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "infra"
ENDPOINT = os.environ.get("LOCALSTACK_ENDPOINT", "http://localhost:4566")
ENV = "it"
PREFIX = f"netdiag-monitor-{ENV}"
TARGETS = [
    {"name": "local-dns", "type": "dns", "host": "localhost", "timeout": 2},
    {"name": "blackhole-http", "type": "http", "url": "http://192.0.2.1/", "timeout": 1},
]


def _terraform(*args: str, state: Path) -> str:
    cmd = ["terraform", f"-chdir={INFRA}", *args]
    if args[0] in ("apply", "destroy", "output"):
        cmd.insert(3, f"-state={state}")
    completed = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=600)
    if completed.returncode != 0:
        raise AssertionError(f"{' '.join(cmd)} falhou:\n{completed.stdout}\n{completed.stderr}")
    return completed.stdout


def _client(service: str):
    return boto3.client(
        service,
        endpoint_url=ENDPOINT,
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
        config=Config(read_timeout=300, retries={"max_attempts": 2}),
    )


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    if shutil.which("terraform") is None:
        pytest.fail("terraform não encontrado no PATH")
    try:
        urllib.request.urlopen(f"{ENDPOINT}/_localstack/health", timeout=5).close()
    except OSError as exc:
        pytest.fail(f"LocalStack indisponível em {ENDPOINT}: {exc}")

    state = tmp_path_factory.mktemp("tf") / "terraform.tfstate"
    tf_vars = [
        "-var=use_localstack=true",
        f"-var=localstack_endpoint={ENDPOINT}",
        f"-var=env={ENV}",
        f"-var=targets={json.dumps(TARGETS)}",
    ]
    _terraform("init", "-input=false", state=state)
    _terraform("apply", "-auto-approve", "-input=false", *tf_vars, state=state)
    try:
        outputs = json.loads(_terraform("output", "-json", state=state))
        yield {key: value["value"] for key, value in outputs.items()}
    finally:
        _terraform("destroy", "-auto-approve", "-input=false", *tf_vars, state=state)


@pytest.fixture(scope="module")
def invocation(stack):
    lam = _client("lambda")
    lam.get_waiter("function_active_v2").wait(FunctionName=stack["function_name"])
    started = datetime.now(UTC)
    response = lam.invoke(FunctionName=stack["function_name"], Payload=b"{}")
    payload = json.loads(response["Payload"].read())
    assert "FunctionError" not in response, payload
    return {"payload": payload, "started": started}


def test_lambda_checa_alvos_e_devolve_resumo(invocation):
    payload = invocation["payload"]

    assert payload["total"] == 2
    assert payload["failed"] == 1
    assert payload["failed_targets"] == ["blackhole-http"]
    by_name = {r["target"]: r for r in payload["results"]}
    assert by_name["local-dns"]["ok"] is True
    assert by_name["local-dns"]["latency_ms"] >= 0


def _stat(cloudwatch, metric, statistic, started, dims):
    deadline = time.monotonic() + 30
    while True:
        datapoints = cloudwatch.get_metric_statistics(
            Namespace="NetDiagMonitor",
            MetricName=metric,
            Dimensions=dims,
            StartTime=started - timedelta(minutes=5),
            EndTime=datetime.now(UTC) + timedelta(minutes=5),
            Period=60,
            Statistics=[statistic],
        )["Datapoints"]
        if datapoints or time.monotonic() > deadline:
            return [p[statistic] for p in datapoints]
        time.sleep(2)


def test_metricas_publicadas_no_cloudwatch(invocation):
    cw = _client("cloudwatch")
    started = invocation["started"]

    def target(name):
        return [{"Name": "Target", "Value": name}]

    assert _stat(cw, "CheckSuccess", "Maximum", started, target("local-dns")) == [1.0]
    assert _stat(cw, "CheckSuccess", "Maximum", started, target("blackhole-http")) == [0.0]
    assert len(_stat(cw, "CheckLatency", "Average", started, target("local-dns"))) == 1
    assert _stat(cw, "CheckLatency", "Average", started, target("blackhole-http")) == []
    assert _stat(cw, "FailedTargets", "Maximum", started, []) == [1.0]


def test_logs_json_no_cloudwatch_logs(stack, invocation):
    logs = _client("logs")
    deadline = time.monotonic() + 60
    events: list[dict] = []
    while time.monotonic() < deadline:
        raw = logs.filter_log_events(logGroupName=stack["log_group_name"])["events"]
        events = []
        for event in raw:
            try:
                events.append(json.loads(event["message"]))
            except json.JSONDecodeError:
                continue  # linhas START/END/REPORT do runtime
        if any(e.get("event") == "summary" for e in events):
            break
        time.sleep(2)

    summary = next(e for e in events if e.get("event") == "summary")
    assert summary["failed_targets"] == ["blackhole-http"]
    checks = [e for e in events if e.get("event") == "check"]
    assert {c["target"] for c in checks} == {"local-dns", "blackhole-http"}


def test_alarmes_criados_e_ligados_ao_sns(stack):
    alarms = _client("cloudwatch").describe_alarms(AlarmNamePrefix=PREFIX)["MetricAlarms"]
    by_name = {a["AlarmName"]: a for a in alarms}

    assert set(by_name) == set(stack["alarm_names"])
    assert set(by_name) == {
        f"{PREFIX}-local-dns-failing",
        f"{PREFIX}-blackhole-http-failing",
        f"{PREFIX}-local-dns-latency-high",
        f"{PREFIX}-blackhole-http-latency-high",
        f"{PREFIX}-lambda-errors",
    }
    for alarm in alarms:
        assert alarm["AlarmActions"] == [stack["sns_topic_arn"]]
    failing = by_name[f"{PREFIX}-blackhole-http-failing"]
    assert failing["MetricName"] == "CheckSuccess"
    assert failing["EvaluationPeriods"] == 3
    assert failing["TreatMissingData"] == "breaching"


def test_sns_dashboard_e_agendamento(stack):
    topics = [t["TopicArn"] for t in _client("sns").list_topics()["Topics"]]
    assert stack["sns_topic_arn"] in topics

    body = json.loads(
        _client("cloudwatch").get_dashboard(DashboardName=stack["dashboard_name"])["DashboardBody"]
    )
    assert len(body["widgets"]) == 6

    events = _client("events")
    rule = events.describe_rule(Name=stack["schedule_rule_name"])
    assert rule["ScheduleExpression"] == "rate(5 minutes)"
    assert rule["State"] == "ENABLED"
    targets = events.list_targets_by_rule(Rule=stack["schedule_rule_name"])["Targets"]
    assert [t["Arn"].split(":")[-1] for t in targets] == [stack["function_name"]]


def test_tags_padrao_nos_recursos(stack):
    expected = {"project": "netdiag-monitor", "env": ENV, "managed-by": "terraform"}
    lam = _client("lambda")
    arn = lam.get_function(FunctionName=stack["function_name"])["Configuration"]["FunctionArn"]
    assert expected.items() <= lam.list_tags(Resource=arn)["Tags"].items()

    sns_tags = _client("sns").list_tags_for_resource(ResourceArn=stack["sns_topic_arn"])["Tags"]
    assert expected.items() <= {t["Key"]: t["Value"] for t in sns_tags}.items()
