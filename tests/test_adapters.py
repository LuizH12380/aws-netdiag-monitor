"""Adaptadores reais testados só com recursos locais (loopback), sem rede externa."""

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from netdiag_monitor.adapters import HttpResponse, http_get, system_resolve, tcp_connect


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
