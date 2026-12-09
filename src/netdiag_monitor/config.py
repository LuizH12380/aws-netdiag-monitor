"""Carregamento e validação da lista de alvos monitorados.

A configuração chega à Lambda como JSON na variável de ambiente ``TARGETS_JSON`` (gerada
pelo Terraform a partir de ``var.targets``). Qualquer erro é detectado antes de checar algo.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

DEFAULT_TIMEOUT = 3.0
SUPPORTED_TYPES = ("dns", "http", "tcp", "tls")
DEFAULT_TLS_PORT = 443
_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class ConfigError(ValueError):
    """Configuração de alvos inválida."""


@dataclass(frozen=True)
class Target:
    name: str
    type: str
    host: str | None = None
    url: str | None = None
    timeout: float = DEFAULT_TIMEOUT
    expected_status: int | None = None
    port: int | None = None


def load_targets(raw: str | list[Any]) -> list[Target]:
    """Valida ``raw`` (JSON ou lista já decodificada) e devolve os alvos normalizados."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"configuração não é JSON válido: {exc.msg}") from exc
    if not isinstance(raw, list) or not raw:
        raise ConfigError("a configuração deve ser uma lista JSON com ao menos um alvo")

    targets: list[Target] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        target = _parse_target(index, item)
        if target.name in seen:
            raise ConfigError(f"nome de alvo duplicado: {target.name!r}")
        seen.add(target.name)
        targets.append(target)
    return targets


def _parse_target(index: int, item: Any) -> Target:
    if not isinstance(item, dict):
        raise ConfigError(f"alvo #{index} deve ser um objeto JSON")

    name = item.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(
            f"alvo #{index}: 'name' obrigatório (1-64 caracteres: letras, dígitos, . _ -)"
        )

    kind = item.get("type")
    if kind not in SUPPORTED_TYPES:
        raise ConfigError(
            f"alvo {name!r}: tipo {kind!r} não suportado (use {', '.join(SUPPORTED_TYPES)})"
        )

    timeout = item.get("timeout", DEFAULT_TIMEOUT)
    if isinstance(timeout, bool) or not isinstance(timeout, int | float) or timeout <= 0:
        raise ConfigError(f"alvo {name!r}: 'timeout' deve ser um número positivo")

    if kind in ("dns", "tcp", "tls"):
        host = item.get("host")
        if not isinstance(host, str) or not host:
            raise ConfigError(f"alvo {name!r}: alvos {kind} exigem 'host'")
        if kind == "dns":
            return Target(name=name, type=kind, host=host, timeout=float(timeout))
        return Target(
            name=name,
            type=kind,
            host=host,
            port=_parse_port(name, item, default=DEFAULT_TLS_PORT if kind == "tls" else None),
            timeout=float(timeout),
        )

    url = item.get("url")
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise ConfigError(
            f"alvo {name!r}: alvos http exigem 'url' começando com http:// ou https://"
        )
    expected = item.get("expected_status")
    if expected is not None and (
        isinstance(expected, bool) or not isinstance(expected, int) or not 100 <= expected <= 599
    ):
        raise ConfigError(f"alvo {name!r}: 'expected_status' deve ser um status HTTP (100-599)")
    return Target(name=name, type=kind, url=url, timeout=float(timeout), expected_status=expected)


def _parse_port(name: str, item: dict[str, Any], *, default: int | None = None) -> int:
    port = item.get("port", default)
    # O jsonencode do Terraform pode serializar number como float (443.0): aceita se for inteiro.
    if isinstance(port, float) and port.is_integer():
        port = int(port)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ConfigError(
            f"alvo {name!r}: alvos {item.get('type')} exigem 'port' inteiro entre 1 e 65535"
        )
    return port
