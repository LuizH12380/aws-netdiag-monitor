import json

import pytest

from netdiag_monitor.config import DEFAULT_TIMEOUT, ConfigError, Target, load_targets


def test_lista_valida_com_timeout_padrao():
    raw = json.dumps(
        [
            {"name": "example-dns", "type": "dns", "host": "example.com"},
            {"name": "example-http", "type": "http", "url": "https://example.com/"},
        ]
    )

    targets = load_targets(raw)

    assert targets == [
        Target(name="example-dns", type="dns", host="example.com", timeout=DEFAULT_TIMEOUT),
        Target(
            name="example-http", type="http", url="https://example.com/", timeout=DEFAULT_TIMEOUT
        ),
    ]
    assert DEFAULT_TIMEOUT == 3.0


def test_aceita_lista_ja_decodificada_e_campos_opcionais():
    targets = load_targets(
        [
            {
                "name": "api",
                "type": "http",
                "url": "https://example.com/health",
                "timeout": 1.5,
                "expected_status": 204,
                "latency_threshold_ms": 500,
            }
        ]
    )

    assert targets[0].timeout == 1.5
    assert targets[0].expected_status == 204


def test_nome_duplicado_e_rejeitado():
    raw = [
        {"name": "dup", "type": "dns", "host": "example.com"},
        {"name": "dup", "type": "dns", "host": "example.org"},
    ]

    with pytest.raises(ConfigError, match="dup"):
        load_targets(raw)


def test_tipo_nao_suportado_e_rejeitado():
    with pytest.raises(ConfigError, match=r"dns.*http"):
        load_targets([{"name": "p", "type": "icmp", "host": "192.0.2.1"}])


@pytest.mark.parametrize(
    ("item", "trecho"),
    [
        ({"type": "dns", "host": "example.com"}, "name"),
        ({"name": "a", "type": "dns"}, "host"),
        ({"name": "a", "type": "http"}, "url"),
        ({"name": "a", "type": "http", "url": "ftp://example.com/"}, "http"),
        ({"name": "a", "type": "dns", "host": "example.com", "timeout": 0}, "timeout"),
        ({"name": "a b", "type": "dns", "host": "example.com"}, "name"),
    ],
)
def test_campos_invalidos_sao_rejeitados(item, trecho):
    with pytest.raises(ConfigError, match=trecho):
        load_targets([item])


@pytest.mark.parametrize("raw", ["não é json", "{}", "[]", "[1]"])
def test_documento_invalido_e_rejeitado(raw):
    with pytest.raises(ConfigError):
        load_targets(raw)
