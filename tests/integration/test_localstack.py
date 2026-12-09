"""Integração ponta a ponta na LocalStack: terraform apply → invocar a Lambda → conferir
métricas, logs, alarmes, dashboard e agendamento → terraform destroy.

Requisitos: LocalStack 4.9 com acesso ao socket do Docker e ``terraform`` no PATH.
Rode com ``LOCALSTACK_ENDPOINT=http://localhost:4566 uv run pytest -m integration``.

Nenhum alvo usa a internet: ``localhost`` (DNS via /etc/hosts do container da Lambda),
``localhost.localstack.cloud:4566`` (a própria LocalStack, resolvida pelo DNS que ela injeta no
container da Lambda) e ``192.0.2.1`` (TEST-NET-1, não roteável) para provocar falhas
determinísticas. O alvo ``localstack-tls`` faz o handshake com o certificado que a LocalStack
serve em ``localhost.localstack.cloud`` (público, baixado por ela na partida); se a LocalStack
estiver sem internet e cair num certificado autoassinado, a checagem falha por verificação e o
teste aceita os dois desfechos.

A regra agendada fica ligada durante o teste; as asserções de métricas toleram uma execução
agendada extra (mesmos valores) para não ficarem instáveis.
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
    {
        "name": "localstack-tcp",
        "type": "tcp",
        "host": "localhost.localstack.cloud",
        "port": 4566,
        "timeout": 2,
    },
    {"name": "blackhole-tcp", "type": "tcp", "host": "192.0.2.1", "port": 443, "timeout": 1},
    {
        "name": "localstack-tls",
        "type": "tls",
        "host": "localhost.localstack.cloud",
        "port": 4566,
        "timeout": 3,
    },
    {"name": "blackhole-tls", "type": "tls", "host": "192.0.2.1", "timeout": 1},
]
ALWAYS_FAILING = ["blackhole-http", "blackhole-tcp", "blackhole-tls"]
NAMES = [t["name"] for t in TARGETS]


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
    try:
        # dentro do try: um apply que falha no meio também é desfeito
        _terraform("apply", "-auto-approve", "-input=false", *tf_vars, state=state)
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


def _expected_failures(payload):
    """Os alvos blackhole sempre falham; ``localstack-tls`` depende do certificado servido."""
    tls = next(r for r in payload["results"] if r["target"] == "localstack-tls")
    failed = set(ALWAYS_FAILING) if tls["ok"] else {*ALWAYS_FAILING, "localstack-tls"}
    return [name for name in NAMES if name in failed]


def test_lambda_checa_alvos_e_devolve_resumo(invocation):
    payload = invocation["payload"]

    assert payload["total"] == 6
    assert payload["failed_targets"] == _expected_failures(payload)
    assert payload["failed"] == len(payload["failed_targets"])
    by_name = {r["target"]: r for r in payload["results"]}
    assert by_name["local-dns"]["ok"] is True
    assert by_name["local-dns"]["latency_ms"] >= 0
    assert by_name["localstack-tcp"]["ok"] is True, by_name["localstack-tcp"]
    assert by_name["localstack-tcp"]["port"] == 4566
    assert by_name["blackhole-tcp"]["ok"] is False
    assert by_name["blackhole-tls"]["ok"] is False
    assert by_name["blackhole-tls"]["port"] == 443
    tls = by_name["localstack-tls"]
    if tls["ok"]:
        assert 0 < tls["days_to_expiry"] < 400
        assert tls["not_after"]
    else:
        assert "certificate" in tls["error"].lower(), tls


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

    # set(): uma execução agendada no meio do teste gera outro ponto com o mesmo valor.
    assert set(_stat(cw, "CheckSuccess", "Maximum", started, target("local-dns"))) == {1.0}
    assert set(_stat(cw, "CheckSuccess", "Maximum", started, target("blackhole-http"))) == {0.0}
    assert set(_stat(cw, "CheckSuccess", "Maximum", started, target("localstack-tcp"))) == {1.0}
    assert set(_stat(cw, "CheckSuccess", "Maximum", started, target("blackhole-tcp"))) == {0.0}
    assert _stat(cw, "CheckLatency", "Average", started, target("local-dns"))
    assert _stat(cw, "CheckLatency", "Average", started, target("blackhole-http")) == []
    assert _stat(cw, "TcpConnectTime", "Average", started, target("localstack-tcp"))
    assert _stat(cw, "CheckLatency", "Average", started, target("localstack-tcp")) == []
    assert set(_stat(cw, "CheckSuccess", "Maximum", started, target("blackhole-tls"))) == {0.0}
    assert _stat(cw, "TlsCertDaysToExpiry", "Minimum", started, target("blackhole-tls")) == []
    failed = _expected_failures(invocation["payload"])
    if "localstack-tls" not in failed:
        days = _stat(cw, "TlsCertDaysToExpiry", "Minimum", started, target("localstack-tls"))
        assert days and all(d > 0 for d in days)
        assert _stat(cw, "CheckLatency", "Average", started, target("localstack-tls"))
    assert set(_stat(cw, "FailedTargets", "Maximum", started, [])) == {float(len(failed))}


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
    assert set(ALWAYS_FAILING) <= set(summary["failed_targets"])
    checks = [e for e in events if e.get("event") == "check"]
    assert {c["target"] for c in checks} == set(NAMES)


def test_alarmes_criados_e_ligados_ao_sns(stack):
    alarms = _client("cloudwatch").describe_alarms(AlarmNamePrefix=PREFIX)["MetricAlarms"]
    by_name = {a["AlarmName"]: a for a in alarms}

    burn_windows = {f"{PREFIX}-{n}-burn-rate-{w}m" for n in NAMES for w in (60, 5, 360, 30)}
    cert_alarms = {f"{PREFIX}-{n}-cert-expiring" for n in ("localstack-tls", "blackhole-tls")}
    assert set(by_name) == set(stack["alarm_names"])
    assert set(by_name) == {
        *(f"{PREFIX}-{n}-failing" for n in NAMES),
        *(
            f"{PREFIX}-{n}-latency-high"
            for n in ("local-dns", "blackhole-http", "localstack-tls", "blackhole-tls")
        ),
        f"{PREFIX}-localstack-tcp-tcp-connect-slow",
        f"{PREFIX}-blackhole-tcp-tcp-connect-slow",
        f"{PREFIX}-lambda-errors",
        *burn_windows,
        *cert_alarms,
    }
    for name, alarm in by_name.items():
        if name in burn_windows:
            expected_actions = []
        elif name in cert_alarms:
            expected_actions = [stack["ticket_topic_arn"]]
        else:
            expected_actions = [stack["sns_topic_arn"]]
        assert alarm["AlarmActions"] == expected_actions, name
    failing = by_name[f"{PREFIX}-blackhole-http-failing"]
    assert failing["MetricName"] == "CheckSuccess"
    assert failing["EvaluationPeriods"] == 3
    assert failing["TreatMissingData"] == "breaching"
    tcp = by_name[f"{PREFIX}-blackhole-tcp-tcp-connect-slow"]
    assert tcp["MetricName"] == "TcpConnectTime"
    assert tcp["Threshold"] == 300
    cert = by_name[f"{PREFIX}-localstack-tls-cert-expiring"]
    assert cert["MetricName"] == "TlsCertDaysToExpiry"
    assert cert["Statistic"] == "Minimum"
    assert cert["ComparisonOperator"] == "LessThanThreshold"
    assert cert["Threshold"] == 14


def test_alarmes_de_burn_rate_multi_janela(stack):
    cw = _client("cloudwatch")
    long_name = f"{PREFIX}-local-dns-burn-rate-60m"
    short_name = f"{PREFIX}-local-dns-burn-rate-5m"
    windows = {
        a["AlarmName"]: a
        for a in cw.describe_alarms(AlarmNames=[long_name, short_name])["MetricAlarms"]
    }
    for name, period in ((long_name, 3600), (short_name, 300)):
        queries = {q["Id"]: q for q in windows[name]["Metrics"]}
        assert queries["success"]["MetricStat"]["Period"] == period
        assert queries["success"]["MetricStat"]["Metric"]["MetricName"] == "CheckSuccess"
        assert queries["burn_rate"]["Expression"] == "(1 - success) * 100 / (100 - 99)"
        assert windows[name]["Threshold"] == 14.4

    composites = cw.describe_alarms(AlarmNamePrefix=PREFIX, AlarmTypes=["CompositeAlarm"])[
        "CompositeAlarms"
    ]
    by_name = {a["AlarmName"]: a for a in composites}
    assert set(by_name) == set(stack["composite_alarm_names"])
    assert set(by_name) == {
        f"{PREFIX}-{n}-slo-{speed}-burn" for n in NAMES for speed in ("fast", "slow")
    }
    composite = by_name[f"{PREFIX}-local-dns-slo-fast-burn"]
    assert composite["AlarmRule"] == f'ALARM("{long_name}") AND ALARM("{short_name}")'
    assert composite["AlarmActions"] == [stack["sns_topic_arn"]]


def test_burn_rate_lento_vai_para_o_topico_de_tickets(stack):
    cw = _client("cloudwatch")
    long_name = f"{PREFIX}-local-dns-burn-rate-360m"
    short_name = f"{PREFIX}-local-dns-burn-rate-30m"
    windows = {
        a["AlarmName"]: a
        for a in cw.describe_alarms(AlarmNames=[long_name, short_name])["MetricAlarms"]
    }
    for name, period in ((long_name, 21600), (short_name, 1800)):
        queries = {q["Id"]: q for q in windows[name]["Metrics"]}
        assert queries["success"]["MetricStat"]["Period"] == period
        assert windows[name]["Threshold"] == 6
        assert windows[name]["AlarmActions"] == []

    slow = cw.describe_alarms(
        AlarmNames=[f"{PREFIX}-local-dns-slo-slow-burn"], AlarmTypes=["CompositeAlarm"]
    )["CompositeAlarms"][0]
    assert slow["AlarmRule"] == f'ALARM("{long_name}") AND ALARM("{short_name}")'
    assert slow["AlarmActions"] == [stack["ticket_topic_arn"]]
    assert stack["ticket_topic_arn"] != stack["sns_topic_arn"]


def test_sns_dashboard_e_agendamento(stack):
    topics = [t["TopicArn"] for t in _client("sns").list_topics()["Topics"]]
    assert stack["sns_topic_arn"] in topics
    assert stack["ticket_topic_arn"] in topics

    body = json.loads(
        _client("cloudwatch").get_dashboard(DashboardName=stack["dashboard_name"])["DashboardBody"]
    )
    assert len(body["widgets"]) == 9  # inclui burn rate, conexão TCP e vencimento TLS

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
