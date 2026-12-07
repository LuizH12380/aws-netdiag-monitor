"""Adaptadores finos que tocam a rede (única camada com I/O de rede além do boto3).

Padrão herdado do netdiag-cli (ADR 0005): a lógica de decisão vive em ``checks.py`` e recebe
estas funções por injeção, o que permite testar tudo com dublês.
"""

from __future__ import annotations

import concurrent.futures
import ipaddress
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from netdiag_monitor import __version__

USER_AGENT = f"aws-netdiag-monitor/{__version__}"


@dataclass(frozen=True)
class HttpResponse:
    status: int


# Assinaturas das dependências injetáveis em netdiag_monitor.checks
Resolver = Callable[[str, float], Sequence[str]]
HttpGet = Callable[[str, float], HttpResponse]
TcpConnect = Callable[[str, int, float], None]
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
    addresses = resolver(host, timeout)
    last_error: OSError = OSError(f"nenhum endereço para {host}")
    for address in addresses:
        remaining = deadline - clock()
        if remaining <= 0:
            raise TimeoutError(f"conexão TCP excedeu {timeout:g}s")
        try:
            sock = connect((address, port), timeout=remaining)
        except OSError as exc:
            last_error = exc
            continue
        sock.close()
        return None
    raise last_error
