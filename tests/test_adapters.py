"""Adaptadores reais testados só com recursos locais (loopback), sem rede externa."""

import socket
import ssl
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import trustme

from netdiag_monitor.adapters import (
    HttpResponse,
    TlsInfo,
    http_get,
    system_resolve,
    tcp_connect,
    tls_handshake,
)


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status = 204 if self.path == "/ok" else 503
        self.send_response(status)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def local_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_system_resolve_literal_ip_nao_consulta_dns():
    assert system_resolve("192.0.2.1", 1.0) == ["192.0.2.1"]


def test_system_resolve_localhost_sem_duplicatas():
    addresses = system_resolve("localhost", 1.0)

    assert addresses
    assert len(addresses) == len(set(addresses))


def test_http_get_devolve_status_de_sucesso(local_server):
    assert http_get(f"{local_server}/ok", 2.0) == HttpResponse(status=204)


def test_http_get_devolve_status_de_erro_sem_levantar(local_server):
    assert http_get(f"{local_server}/falha", 2.0) == HttpResponse(status=503)


@pytest.fixture
def closed_port():
    """Porta de loopback reservada (bind) mas sem listen: conexão recusada determinística,
    sem depender de nenhuma porta "conhecida" estar livre na máquina."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    yield sock.getsockname()[1]
    sock.close()


@pytest.fixture
def open_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    yield sock.getsockname()[1]
    sock.close()


def test_http_get_conexao_recusada_levanta_oserror(closed_port):
    with pytest.raises(OSError):
        http_get(f"http://127.0.0.1:{closed_port}/", 1.0)


# ---------- tcp_connect ----------


def test_tcp_connect_porta_aberta_nao_levanta(open_port):
    assert tcp_connect("127.0.0.1", open_port, 2.0) is None


def test_tcp_connect_porta_fechada_levanta_connection_refused(closed_port):
    with pytest.raises(ConnectionRefusedError):
        tcp_connect("127.0.0.1", closed_port, 2.0)


def test_tcp_connect_tenta_o_proximo_endereco_com_o_tempo_restante():
    attempts = []
    readings = iter([0.0, 0.5, 1.2])

    def connect(address, timeout):
        attempts.append((address, timeout))
        if address[0] == "2001:db8::1":
            raise OSError(101, "Network is unreachable")
        return _FakeSocket()

    tcp_connect(
        "example.com",
        443,
        3.0,
        resolver=lambda host, timeout: ["2001:db8::1", "192.0.2.1"],
        connect=connect,
        clock=lambda: next(readings),
    )

    assert attempts == [(("2001:db8::1", 443), 2.5), (("192.0.2.1", 443), pytest.approx(1.8))]


def test_tcp_connect_timeout_total_inclui_a_resolucao():
    readings = iter([0.0, 3.5])

    def connect(address, timeout):
        raise AssertionError("não deveria conectar sem tempo restante")

    with pytest.raises(TimeoutError):
        tcp_connect(
            "example.com",
            443,
            3.0,
            resolver=lambda host, timeout: ["192.0.2.1"],
            connect=connect,
            clock=lambda: next(readings),
        )


def test_tcp_connect_repassa_o_ultimo_erro():
    def connect(address, timeout):
        raise ConnectionRefusedError(111, "Connection refused")

    with pytest.raises(ConnectionRefusedError):
        tcp_connect(
            "example.com",
            443,
            3.0,
            resolver=lambda host, timeout: ["192.0.2.1", "192.0.2.2"],
            connect=connect,
            clock=lambda: 0.0,
        )


class _FakeSocket:
    closed = False

    def close(self):
        self.closed = True


# ---------- tls_handshake (servidor TLS de loopback com CA de teste) ----------

CERT_NOT_AFTER = datetime(2031, 5, 17, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def test_ca():
    return trustme.CA()


@pytest.fixture
def tls_server(test_ca):
    """Aceita conexões TLS em 127.0.0.1 com certificado de ``localhost``/``127.0.0.1``."""
    cert = test_ca.issue_cert("localhost", "127.0.0.1", not_after=CERT_NOT_AFTER)
    server_ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    cert.configure_cert(server_ctx)
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    listener.settimeout(5)

    def serve():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            try:
                with server_ctx.wrap_socket(conn, server_side=True):
                    pass
            except (OSError, ssl.SSLError):
                pass  # cliente que recusa o certificado derruba o handshake

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    yield listener.getsockname()[1]
    listener.close()


@pytest.fixture
def trusting_context(test_ca):
    ctx = ssl.create_default_context()
    test_ca.configure_trust(ctx)
    return ctx


def test_tls_handshake_devolve_vencimento_do_certificado(tls_server, trusting_context):
    info = tls_handshake("localhost", tls_server, 3.0, context=trusting_context)

    assert info == TlsInfo(not_after=CERT_NOT_AFTER)


def test_tls_handshake_verifica_o_nome_do_host(tls_server, trusting_context):
    with pytest.raises(ssl.SSLCertVerificationError, match=r"(?i)hostname|match"):
        tls_handshake("127.0.0.2", tls_server, 3.0, context=trusting_context, resolver=_to_loopback)


def test_tls_handshake_rejeita_ca_nao_confiavel(tls_server):
    # contexto padrão: só as CAs do sistema, que não incluem a CA de teste
    with pytest.raises(ssl.SSLCertVerificationError):
        tls_handshake("localhost", tls_server, 3.0)


def test_tls_handshake_porta_fechada_levanta_connection_refused(closed_port):
    with pytest.raises(ConnectionRefusedError):
        tls_handshake("127.0.0.1", closed_port, 2.0)


def test_tls_handshake_timeout_quando_o_servidor_nao_responde(open_port):
    # o listen aceita o TCP, mas ninguém fala TLS: o handshake estoura o tempo restante
    with pytest.raises(TimeoutError):
        tls_handshake("127.0.0.1", open_port, 0.5)


def _to_loopback(host, timeout):
    return ["127.0.0.1"]
