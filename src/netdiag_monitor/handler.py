"""Ponto de entrada da Lambda: checa os alvos, publica métricas e escreve logs JSON.

Variáveis de ambiente:

- ``TARGETS_JSON`` (obrigatória): lista JSON de alvos (ver ``config.py``);
- ``METRIC_NAMESPACE`` (opcional): namespace das métricas, padrão ``NetDiagMonitor``.
"""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from netdiag_monitor.adapters import (
    Clock,
    HttpGet,
    Resolver,
    TcpConnect,
    TlsHandshake,
    http_get,
    system_resolve,
    tcp_connect,
    tls_handshake,
)
from netdiag_monitor.checks import run_checks
from netdiag_monitor.config import ConfigError, load_targets
from netdiag_monitor.logs import Writer, check_event, emit, summary_event
from netdiag_monitor.metrics import NAMESPACE, MetricsClient, build_metric_data, publish_metrics


def run(
    environ: Mapping[str, str],
    *,
    cloudwatch: MetricsClient,
    resolver: Resolver = system_resolve,
    http_get: HttpGet = http_get,
    tcp_connect: TcpConnect = tcp_connect,
    tls_handshake: TlsHandshake = tls_handshake,
    clock: Clock = time.perf_counter,
    write: Writer = print,
) -> dict[str, Any]:
    """Executa um ciclo completo e devolve o resumo (também logado)."""
    try:
        raw = environ.get("TARGETS_JSON")
        if raw is None:
            raise ConfigError("variável de ambiente TARGETS_JSON não definida")
        targets = load_targets(raw)
    except ConfigError as exc:
        emit({"level": "ERROR", "event": "config_error", "error": str(exc)}, write=write)
        raise

    start = clock()
    results = run_checks(
        targets,
        resolver=resolver,
        http_get=http_get,
        tcp_connect=tcp_connect,
        tls_handshake=tls_handshake,
        clock=clock,
    )
    duration_ms = (clock() - start) * 1000

    for result in results:
        emit(check_event(result), write=write)

    namespace = environ.get("METRIC_NAMESPACE") or NAMESPACE
    publish_metrics(
        cloudwatch, build_metric_data(results, timestamp=datetime.now(UTC)), namespace=namespace
    )

    summary = summary_event(results, duration_ms=duration_ms)
    emit(summary, write=write)
    return {**summary, "results": [r.to_dict() for r in results]}


def lambda_handler(event: Any, context: Any) -> dict[str, Any]:
    import boto3  # disponível no runtime da Lambda; import tardio acelera os testes

    return run(os.environ, cloudwatch=boto3.client("cloudwatch"))
