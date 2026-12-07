"""Checagens DNS, HTTP e TCP (núcleo testável com dublês)."""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from netdiag_monitor.adapters import (
    Clock,
    HttpGet,
    Resolver,
    TcpConnect,
    http_get,
    system_resolve,
    tcp_connect,
)
from netdiag_monitor.config import Target


@dataclass(frozen=True)
class CheckResult:
    target: str
    type: str
    ok: bool
    latency_ms: float | None = None
    error: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "target": self.target,
            "type": self.type,
            "ok": self.ok,
            "latency_ms": None if self.latency_ms is None else round(self.latency_ms, 3),
            "error": self.error,
        }
        data.update(self.detail)
        return data


def check_dns(
    target: Target, *, resolver: Resolver = system_resolve, clock: Clock = time.perf_counter
) -> CheckResult:
    """Resolve ``target.host``; sucesso se ao menos um endereço voltar."""
    assert target.host is not None
    start = clock()
    try:
        addresses = list(resolver(target.host, target.timeout))
    except TimeoutError:
        clock()
        return _fail(target, f"timeout após {target.timeout:g}s")
    except OSError as exc:
        clock()
        return _fail(target, _describe(exc))
    elapsed_ms = (clock() - start) * 1000
    if not addresses:
        return _fail(target, "nenhum endereço encontrado")
    return CheckResult(target.name, target.type, True, elapsed_ms, detail={"addresses": addresses})


def check_http(
    target: Target, *, http_get: HttpGet = http_get, clock: Clock = time.perf_counter
) -> CheckResult:
    """Faz GET em ``target.url``; sucesso se o status for o esperado (ou < 400)."""
    assert target.url is not None
    start = clock()
    try:
        response = http_get(target.url, target.timeout)
    except TimeoutError:
        clock()
        return _fail(target, f"timeout após {target.timeout:g}s")
    except OSError as exc:
        clock()
        return _fail(target, _describe(exc))
    elapsed_ms = (clock() - start) * 1000
    status = response.status
    detail = {"status": status}

    if target.expected_status is not None:
        if status != target.expected_status:
            return _fail(
                target, f"status {status} diferente do esperado {target.expected_status}", detail
            )
    elif status >= 400:
        return _fail(target, f"status {status} indica erro (esperado < 400)", detail)
    return CheckResult(target.name, target.type, True, elapsed_ms, detail=detail)


def check_tcp(
    target: Target, *, tcp_connect: TcpConnect = tcp_connect, clock: Clock = time.perf_counter
) -> CheckResult:
    """Conecta em ``target.host:target.port``; sucesso se o handshake completar no timeout."""
    assert target.host is not None and target.port is not None
    detail = {"port": target.port}
    start = clock()
    try:
        tcp_connect(target.host, target.port, target.timeout)
    except TimeoutError:
        clock()
        return _fail(target, f"timeout após {target.timeout:g}s", detail)
    except OSError as exc:
        clock()
        return _fail(target, _describe(exc), detail)
    elapsed_ms = (clock() - start) * 1000
    return CheckResult(target.name, target.type, True, elapsed_ms, detail=detail)


def run_checks(
    targets: Sequence[Target],
    *,
    resolver: Resolver = system_resolve,
    http_get: HttpGet = http_get,
    tcp_connect: TcpConnect = tcp_connect,
    clock: Clock = time.perf_counter,
) -> list[CheckResult]:
    """Checa todos os alvos em sequência; exceção inesperada em um alvo vira falha dele."""
    results: list[CheckResult] = []
    for target in targets:
        try:
            if target.type == "dns":
                result = check_dns(target, resolver=resolver, clock=clock)
            elif target.type == "tcp":
                result = check_tcp(target, tcp_connect=tcp_connect, clock=clock)
            else:
                result = check_http(target, http_get=http_get, clock=clock)
        except Exception as exc:
            result = _fail(target, f"erro inesperado: {type(exc).__name__}: {exc}")
        results.append(result)
    return results


def _fail(target: Target, error: str, detail: dict[str, Any] | None = None) -> CheckResult:
    return CheckResult(target.name, target.type, False, None, error, detail or {})


def _describe(exc: OSError) -> str:
    return exc.strerror or str(exc) or type(exc).__name__
