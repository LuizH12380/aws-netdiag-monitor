# ADR 0005 — Copiar a lógica mínima do netdiag-cli em vez de usá-lo como dependência

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

O repositório [netdiag-cli](https://github.com/LuizH12380/netdiag-cli) já resolve DNS,
mede latência (ICMP com fallback TCP) e traça rota, com núcleo puro e adaptadores injetáveis.
Seria natural reutilizá-lo aqui.

## Decisão

**Copiar e adaptar a lógica mínima**, sem dependência de pacote:

- a resolução DNS (`getaddrinfo` sem duplicatas, literal IP devolvido sem consulta) e o padrão
  de **dependências injetáveis** (resolvedor, cliente HTTP, relógio) vêm do `netdiag-cli`;
- a checagem HTTP é nova (o `netdiag-cli` não tem);
- ICMP e rota não são copiados (ADR 0003).

Motivos:

- o `netdiag-cli` não está publicado no PyPI; depender dele via Git exigiria empacotar
  dependências no zip da Lambda (hoje o zip tem só o nosso pacote);
- ~90% do `netdiag-cli` (parsers de `ping`/`tracepath`, CLI, relatório em texto) não serve na
  Lambda;
- versões independentes evitam acoplar o ciclo de release dos dois projetos.

## Alternativas consideradas

- **Dependência Git (`netdiag-cli @ git+https://...`)** empacotada no zip ou numa Lambda Layer.
- **Extrair um pacote comum `netdiag-core`** usado pelos dois: faz sentido se surgir um
  terceiro consumidor; fica no roadmap.

## Consequências

- Há duplicação pequena (~30 linhas) de lógica de DNS; correções precisam ser replicadas à mão.
- O zip da Lambda continua mínimo e sem dependências de terceiros.
