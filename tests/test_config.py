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


def test_alvo_tcp_valido():
    targets = load_targets(
        [{"name": "example-https-port", "type": "tcp", "host": "example.com", "port": 443}]
    )

    assert targets == [
        Target(
            name="example-https-port",
            type="tcp",
            host="example.com",
            port=443,
            timeout=DEFAULT_TIMEOUT,
        )
    ]


def test_alvo_tcp_aceita_limiar_de_conexao_do_terraform():
    targets = load_targets(
        [
            {
                "name": "db",
                "type": "tcp",
                "host": "192.0.2.20",
                "port": 5432,
                "timeout": 1,
                "connect_threshold_ms": 200,
            }
        ]
    )

    assert targets[0].port == 5432
    assert targets[0].timeout == 1.0


@pytest.mark.parametrize(
    "port", [None, 0, 65536, -1, "443", 443.5, True], ids=lambda p: f"port={p!r}"
)
def test_porta_tcp_invalida_e_rejeitada(port):
    item = {"name": "t", "type": "tcp", "host": "example.com"}
    if port is not None:
        item["port"] = port

    with pytest.raises(ConfigError, match="port"):
        load_targets([item])


def test_alvo_tcp_exige_host():
    with pytest.raises(ConfigError, match="host"):
        load_targets([{"name": "t", "type": "tcp", "port": 443}])


def test_porta_inteira_vinda_do_terraform_como_float_e_aceita():
    # jsonencode do Terraform serializa number inteiro como 443, mas aceitar 443.0 evita surpresa
    targets = load_targets([{"name": "t", "type": "tcp", "host": "example.com", "port": 443.0}])

    assert targets[0].port == 443
    assert isinstance(targets[0].port, int)


def test_alvo_tls_usa_porta_443_por_padrao():
    targets = load_targets([{"name": "example-cert", "type": "tls", "host": "example.com"}])

    assert targets == [
        Target(name="example-cert", type="tls", host="example.com", port=443, timeout=3.0)
    ]


def test_alvo_tls_aceita_porta_e_limiar_de_dias_do_terraform():
    targets = load_targets(
        [
            {
                "name": "smtps",
                "type": "tls",
                "host": "mail.example.com",
                "port": 465.0,
                "timeout": 2,
                "cert_expiry_threshold_days": 30,
            }
        ]
    )

    assert targets[0].port == 465
    assert targets[0].timeout == 2.0


@pytest.mark.parametrize("port", [0, 65536, "443", True], ids=lambda p: f"port={p!r}")
def test_porta_tls_invalida_e_rejeitada(port):
    with pytest.raises(ConfigError, match="port"):
        load_targets([{"name": "t", "type": "tls", "host": "example.com", "port": port}])


def test_alvo_tls_exige_host():
    with pytest.raises(ConfigError, match="host"):
        load_targets([{"name": "t", "type": "tls", "port": 443}])


def test_tipo_nao_suportado_e_rejeitado():
    with pytest.raises(ConfigError, match=r"dns.*http.*tcp.*tls"):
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
