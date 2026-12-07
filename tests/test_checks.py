import socket

import pytest

from netdiag_monitor.adapters import HttpResponse
from netdiag_monitor.checks import CheckResult, check_dns, check_http, run_checks
from netdiag_monitor.config import Target

DNS = Target(name="example-dns", type="dns", host="example.com", timeout=2)
HTTP = Target(name="example-http", type="http", url="https://example.com/", timeout=3)


def fake_clock(*readings):
    values = list(readings)
    return lambda: values.pop(0)


# ---------- DNS ----------


def test_dns_sucesso_mede_latencia_em_ms():
    calls = []

    def resolver(host, timeout):
        calls.append((host, timeout))
        return ["192.0.2.10", "2001:db8::10"]

    result = check_dns(DNS, resolver=resolver, clock=fake_clock(10.000, 10.012))

    assert calls == [("example.com", 2)]
    assert result == CheckResult(
        target="example-dns",
        type="dns",
        ok=True,
        latency_ms=pytest.approx(12.0),
        detail={"addresses": ["192.0.2.10", "2001:db8::10"]},
    )


def test_dns_nome_inexistente_e_falha_com_mensagem():
    def resolver(host, timeout):
        raise socket.gaierror(-2, "Name or service not known")

    result = check_dns(DNS, resolver=resolver, clock=fake_clock(1.0, 1.5))

    assert result.ok is False
    assert result.latency_ms is None
    assert "Name or service not known" in result.error


def test_dns_sem_enderecos_e_falha():
    result = check_dns(DNS, resolver=lambda h, t: [], clock=fake_clock(0.0, 0.001))

    assert result.ok is False
    assert "nenhum endereço" in result.error


# ---------- HTTP ----------


def test_http_200_sem_status_esperado_e_sucesso():
    calls = []

    def http_get(url, timeout):
        calls.append((url, timeout))
        return HttpResponse(status=200)

    result = check_http(HTTP, http_get=http_get, clock=fake_clock(5.0, 5.080))

    assert calls == [("https://example.com/", 3)]
    assert result.ok is True
    assert result.latency_ms == pytest.approx(80.0)
    assert result.detail == {"status": 200}


def test_http_status_inesperado_e_falha():
    target = Target(
        name="api", type="http", url="https://example.com/", timeout=3, expected_status=200
    )

    result = check_http(
        target, http_get=lambda u, t: HttpResponse(status=503), clock=fake_clock(0.0, 0.1)
    )

    assert result.ok is False
    assert result.detail == {"status": 503}
    assert "503" in result.error and "200" in result.error


def test_http_status_4xx_sem_esperado_e_falha():
    result = check_http(
        HTTP, http_get=lambda u, t: HttpResponse(status=404), clock=fake_clock(0.0, 0.1)
    )

    assert result.ok is False
    assert "404" in result.error


def test_http_status_esperado_diferente_de_200_e_sucesso():
    target = Target(
        name="api", type="http", url="https://example.com/", timeout=3, expected_status=301
    )

    result = check_http(
        target, http_get=lambda u, t: HttpResponse(status=301), clock=fake_clock(0.0, 0.02)
    )

    assert result.ok is True


def test_http_timeout_e_falha():
    def http_get(url, timeout):
        raise TimeoutError("timed out")

    result = check_http(HTTP, http_get=http_get, clock=fake_clock(0.0, 3.0))

    assert result.ok is False
    assert result.latency_ms is None
    assert "timeout" in result.error


def test_http_erro_de_conexao_e_falha():
    def http_get(url, timeout):
        raise ConnectionRefusedError(111, "Connection refused")

    result = check_http(HTTP, http_get=http_get, clock=fake_clock(0.0, 0.01))

    assert result.ok is False
    assert "Connection refused" in result.error


# ---------- run_checks ----------


def test_run_checks_isola_excecao_inesperada():
    def resolver(host, timeout):
        raise RuntimeError("bug inesperado")

    results = run_checks(
        [DNS, HTTP],
        resolver=resolver,
        http_get=lambda u, t: HttpResponse(status=200),
        clock=fake_clock(0.0, 0.0, 1.0, 1.05),
    )

    assert [r.target for r in results] == ["example-dns", "example-http"]
    assert results[0].ok is False
    assert "RuntimeError" in results[0].error
    assert results[1].ok is True


def test_check_result_to_dict_e_serializavel():
    result = CheckResult(target="a", type="dns", ok=False, error="x")

    assert result.to_dict() == {
        "target": "a",
        "type": "dns",
        "ok": False,
        "latency_ms": None,
        "error": "x",
    }
