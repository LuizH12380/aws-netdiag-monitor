"""Adaptadores finos que tocam a rede (única camada com I/O de rede além do boto3).

Padrão herdado do netdiag-cli (ADR 0005): a lógica de decisão vive em ``checks.py`` e recebe
estas funções por injeção, o que permite testar tudo com dublês.
"""

from __future__ import annotations

import concurrent.futures
import ipaddress
import socket
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from netdiag_monitor import __version__

USER_AGENT = f"aws-netdiag-monitor/{__version__}"


@dataclass(frozen=True)
class HttpResponse:
    status: int


@dataclass(frozen=True)
class TlsInfo:
    not_after: datetime


# Assinaturas das dependências injetáveis em netdiag_monitor.checks
Resolver = Callable[[str, float], Sequence[str]]
HttpGet = Callable[[str, float], HttpResponse]
TcpConnect = Callable[[str, int, float], None]
TlsHandshake = Callable[[str, int, float], TlsInfo]
Clock = Callable[[], float]


def system_resolve(host: str, timeout: float) -> list[str]:
    """Resolve ``host`` (IPv4 e IPv6, sem duplicatas, na ordem do resolvedor).

    Literais IP voltam sem consultar o DNS. ``getaddrinfo`` não aceita timeout, então a
    consulta roda numa thread e ``TimeoutError`` é levantado se passar de ``timeout``.
    """
    try:
        return [str(ipaddress.ip_address(host))]
    except ValueError:
        pass

    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(socket.getaddrinfo, host, None, type=socket.SOCK_STREAM)
    try:
        infos = future.result(timeout=timeout)
    except concurrent.futures.TimeoutError as exc:
        raise TimeoutError(f"resolução DNS excedeu {timeout:g}s") from exc
    finally:
        executor.shutdown(wait=False)

    addresses: list[str] = []
    for *_, sockaddr in infos:
        address = str(sockaddr[0])
        if address not in addresses:
            addresses.append(address)
    return addresses


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Não segue redirecionamentos: o status medido é o da primeira resposta."""

    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def http_get(url: str, timeout: float) -> HttpResponse:
    """Faz ``GET url`` e devolve o status. Status de erro HTTP não levanta exceção.

    Falhas de transporte (DNS, conexão recusada, timeout) levantam ``OSError``
    (``TimeoutError`` no caso de timeout).
    """
    request = urllib.request.Request(url, method="GET", headers={"User-Agent": USER_AGENT})
    try:
        with _opener.open(request, timeout=timeout) as response:
            return HttpResponse(status=response.status)
    except urllib.error.HTTPError as exc:
        exc.close()
        return HttpResponse(status=exc.code)
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, OSError):
            raise reason from exc
        raise OSError(str(reason)) from exc


def tcp_connect(
    host: str,
    port: int,
    timeout: float,
    *,
    resolver: Resolver = system_resolve,
    connect: Callable[..., socket.socket] = socket.create_connection,
    clock: Clock = time.monotonic,
) -> None:
    """Abre e fecha uma conexão TCP com ``host:port`` sem enviar dados.

    ``timeout`` é o limite **total** (resolução + tentativas): cada endereço resolvido é
    tentado em ordem com o tempo que sobrou. Sem tempo restante levanta ``TimeoutError``;
    se todos os endereços falharem, levanta o erro da última tentativa (``OSError``).
    """
    deadline = clock() + timeout
    _open_tcp(host, port, timeout, deadline, resolver, connect, clock).close()


def tls_handshake(
    host: str,
    port: int,
    timeout: float,
    *,
    context: ssl.SSLContext | None = None,
    resolver: Resolver = system_resolve,
    connect: Callable[..., socket.socket] = socket.create_connection,
    clock: Clock = time.monotonic,
) -> TlsInfo:
    """Conecta em ``host:port``, faz o handshake TLS e devolve o vencimento do certificado.

    O contexto padrão verifica a cadeia (CAs do sistema) e o nome (SNI = ``host``); falhas
    levantam ``ssl.SSLCertVerificationError`` (um ``OSError``). ``timeout`` é total, como em
    :func:`tcp_connect`. Nenhum dado de aplicação é enviado.
    """
    deadline = clock() + timeout
    sock = _open_tcp(host, port, timeout, deadline, resolver, connect, clock)
    try:
        sock.settimeout(_remaining(deadline, timeout, clock))
        ctx = context or ssl.create_default_context()
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            cert = tls.getpeercert()
    finally:
        sock.close()
    if not cert or "notAfter" not in cert:
        raise ssl.SSLError("certificado do servidor sem notAfter")
    return TlsInfo(
        not_after=datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), UTC)
    )


def _remaining(deadline: float, timeout: float, clock: Clock) -> float:
    remaining = deadline - clock()
    if remaining <= 0:
        raise TimeoutError(f"conexão excedeu {timeout:g}s")
    return remaining


def _open_tcp(
    host: str,
    port: int,
    timeout: float,
    deadline: float,
    resolver: Resolver,
    connect: Callable[..., socket.socket],
    clock: Clock,
) -> socket.socket:
    """Tenta cada endereço de ``host`` em ordem com o tempo restante até ``deadline``."""
    addresses = resolver(host, timeout)
    last_error: OSError = OSError(f"nenhum endereço para {host}")
    for address in addresses:
        remaining = deadline - clock()
        if remaining <= 0:
            raise TimeoutError(f"conexão TCP excedeu {timeout:g}s")
        try:
            return connect((address, port), timeout=remaining)
        except OSError as exc:
            last_error = exc
    raise last_error
