import json

from netdiag_monitor.checks import CheckResult
from netdiag_monitor.logs import check_event, emit, summary_event

OK = CheckResult(target="a", type="http", ok=True, latency_ms=12.3456, detail={"status": 200})
FAIL = CheckResult(target="b", type="dns", ok=False, error="timeout após 2s")


def test_evento_de_checagem():
    assert check_event(OK) == {
        "level": "INFO",
        "event": "check",
        "target": "a",
        "type": "http",
        "ok": True,
        "latency_ms": 12.346,
        "error": None,
        "status": 200,
    }
    assert check_event(FAIL)["level"] == "WARNING"


def test_evento_de_resumo():
    event = summary_event([OK, FAIL], duration_ms=40.04)

    assert event == {
        "level": "WARNING",
        "event": "summary",
        "total": 2,
        "failed": 1,
        "failed_targets": ["b"],
        "duration_ms": 40.0,
    }
    assert summary_event([OK], duration_ms=1)["level"] == "INFO"


def test_emit_escreve_uma_linha_json():
    lines = []

    emit({"event": "check", "target": "ação"}, write=lines.append)

    assert len(lines) == 1
    assert "\n" not in lines[0]
    assert json.loads(lines[0]) == {"event": "check", "target": "ação"}
