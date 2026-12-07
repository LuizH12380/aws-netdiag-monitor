"""Adaptadores reais testados só com recursos locais (loopback), sem rede externa."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from netdiag_monitor.adapters import HttpResponse, http_get, system_resolve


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


def test_http_get_conexao_recusada_levanta_oserror():
    with pytest.raises(OSError):
        http_get("http://127.0.0.1:9/", 1.0)
