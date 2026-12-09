"""Métricas customizadas no CloudWatch via PutMetricData (ADR 0004)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any, Protocol

from netdiag_monitor.checks import CheckResult

NAMESPACE = "NetDiagMonitor"
# O tempo de handshake TCP é quase um RTT; não se mistura com a latência DNS/HTTP (ADR 0006).
LATENCY_METRIC = {"tcp": "TcpConnectTime"}
BATCH_SIZE = 20  # conservador: limite histórico do PutMetricData, aceito por qualquer emulador


class MetricsClient(Protocol):
    def put_metric_data(self, **kwargs: Any) -> Any: ...


def build_metric_data(
    results: Sequence[CheckResult], *, timestamp: datetime
) -> list[dict[str, Any]]:
    """Monta os pontos: ``CheckSuccess`` por alvo; em sucesso, ``TcpConnectTime`` para alvos
    ``tcp`` ou ``CheckLatency`` para os demais, mais ``TlsCertDaysToExpiry`` para alvos
    ``tls``; e ``FailedTargets`` (sem dimensão) uma vez por execução."""
    data: list[dict[str, Any]] = []
    for result in results:
        dims = [{"Name": "Target", "Value": result.target}]
        data.append(
            {
                "MetricName": "CheckSuccess",
                "Dimensions": dims,
                "Timestamp": timestamp,
                "Value": 1 if result.ok else 0,
                "Unit": "None",
            }
        )
        if result.ok and result.latency_ms is not None:
            data.append(
                {
                    "MetricName": LATENCY_METRIC.get(result.type, "CheckLatency"),
                    "Dimensions": dims,
                    "Timestamp": timestamp,
                    "Value": round(result.latency_ms, 3),
                    "Unit": "Milliseconds",
                }
            )
        days = result.detail.get("days_to_expiry")
        if result.ok and result.type == "tls" and days is not None:
            data.append(
                {
                    "MetricName": "TlsCertDaysToExpiry",
                    "Dimensions": dims,
                    "Timestamp": timestamp,
                    "Value": days,
                    "Unit": "None",  # o CloudWatch não tem unidade "dias"
                }
            )
    data.append(
        {
            "MetricName": "FailedTargets",
            "Dimensions": [],
            "Timestamp": timestamp,
            "Value": sum(1 for r in results if not r.ok),
            "Unit": "Count",
        }
    )
    return data


def publish_metrics(
    client: MetricsClient,
    data: Sequence[dict[str, Any]],
    *,
    namespace: str = NAMESPACE,
    batch_size: int = BATCH_SIZE,
) -> int:
    """Envia ``data`` em lotes; devolve o número de chamadas. Erros da API propagam."""
    calls = 0
    for start in range(0, len(data), batch_size):
        client.put_metric_data(
            Namespace=namespace, MetricData=list(data[start : start + batch_size])
        )
        calls += 1
    return calls
