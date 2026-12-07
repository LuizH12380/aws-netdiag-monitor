"""Logs estruturados: um JSON por linha (o CloudWatch Logs indexa os campos)."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

from netdiag_monitor.checks import CheckResult

Writer = Callable[[str], Any]


def check_event(result: CheckResult) -> dict[str, Any]:
    return {"level": "INFO" if result.ok else "WARNING", "event": "check", **result.to_dict()}


def summary_event(results: Sequence[CheckResult], *, duration_ms: float) -> dict[str, Any]:
    failed = [r.target for r in results if not r.ok]
    return {
        "level": "WARNING" if failed else "INFO",
        "event": "summary",
        "total": len(results),
        "failed": len(failed),
        "failed_targets": failed,
        "duration_ms": round(duration_ms, 1),
    }


def emit(record: dict[str, Any], *, write: Writer = print) -> None:
    """Escreve ``record`` como uma única linha JSON (UTF-8 preservado)."""
    write(json.dumps(record, ensure_ascii=False, separators=(",", ":"), default=str))
