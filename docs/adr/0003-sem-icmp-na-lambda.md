# ADR 0003 — Sem ICMP na Lambda: checagens DNS e HTTP

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

O `netdiag-cli` mede latência com `ping` (ICMP) e rota com `tracepath`. Na AWS Lambda:

- o processo roda sem `CAP_NET_RAW`, então sockets raw/ICMP não podem ser abertos;
- o binário `ping` não existe na imagem do runtime e, mesmo empacotado, falharia pelo motivo acima;
- `traceroute`/`tracepath` dependem de ICMP/TTL e têm o mesmo problema.

## Decisão

A fatia mínima oferece dois tipos de alvo:

- **`dns`**: resolve o nome com `socket.getaddrinfo` e mede o tempo da resolução;
- **`http`**: faz uma requisição `GET` (via `urllib`) e mede o tempo até a resposta, comparando
  o status com o esperado (padrão: qualquer status < 400).

Latência "de rede" passa a ser medida na camada de aplicação (tempo de resolução DNS e tempo de
resposta HTTP). Uma checagem **TCP connect** (porta arbitrária, como o fallback do `netdiag-cli`)
foi adicionada depois ([ADR 0006](0006-tcp-e-burn-rate.md)).

## Alternativas consideradas

- **Lambda com imagem de container contendo `ping`:** continua sem `CAP_NET_RAW`.
- **Fargate/EC2 para ICMP:** custo e operação desproporcionais (ADR 0001).
- **CloudWatch Internet Monitor / Network Monitor:** gerenciados, mas pagos e não emulados na
  LocalStack gratuita.

## Consequências

- Alvos que só respondem a ICMP não podem ser monitorados por este projeto.
- A latência medida inclui handshake TCP/TLS e tempo do servidor no caso HTTP; os limiares
  de alarme devem ser escolhidos sabendo disso.
