# ADR 0001 — Escolha de stack

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

Queremos um monitor de rede **serverless** que rode periodicamente, sem servidor para manter,
e cuja saída principal seja **observabilidade**: métricas, logs, alarmes e um dashboard. O
projeto é de portfólio, então precisa ser reproduzível por qualquer pessoa sem custo, testável
sem rede externa e descrito como código.

## Decisão

- **Execução:** AWS Lambda com runtime **Python 3.13**, disparada por uma **regra agendada do
  EventBridge** (`rate(5 minutes)` por padrão).
- **Código da Lambda:** só biblioteca padrão + o `boto3` que já vem no runtime. Sem camadas nem
  dependências empacotadas: o zip tem apenas o pacote `netdiag_monitor`.
- **Observabilidade:** métricas customizadas no CloudWatch (ver ADR 0004), logs JSON
  estruturados no CloudWatch Logs, alarmes do CloudWatch notificando um tópico **SNS** e um
  **dashboard** do CloudWatch.
- **Infraestrutura como código:** **Terraform 1.17** com os providers `hashicorp/aws` (~> 6.0) e
  `hashicorp/archive` (empacota o zip da Lambda).
- **Ferramentas de desenvolvimento:** `uv` (ambiente e lock), `pytest` (testes), `moto` (dublê
  do CloudWatch nos unitários), `ruff` (lint e formatação), `terraform test` com `mock_provider`
  (testes do plano sem nuvem) e **boto3** nos testes de integração (no lugar do AWS CLI /
  `awslocal`, que exigiria mais uma ferramenta instalada).
- **Processo:** requisitos em OpenSpec, TDD (teste antes do código) e ADRs.

## Alternativas consideradas

- **AWS SAM / Serverless Framework / CDK:** mais abstração e geração de CloudFormation; o
  objetivo aqui é exercitar Terraform, que é agnóstico de nuvem e muito usado em operações.
- **Container no ECS/Fargate ou EC2 com cron:** permitiria ICMP, mas custa por hora e exige
  manter rede/instância; desproporcional para checagens a cada 5 minutos.
- **CloudWatch Synthetics (canaries):** solução gerenciada para HTTP, porém mais cara
  (cobrança por execução de canary), sem DNS puro e não emulada na LocalStack gratuita.
- **Node.js/Go na Lambda:** possíveis, mas Python permite reaproveitar a lógica do
  `netdiag-cli` (ADR 0005).

## Consequências

- Custo praticamente zero no nível gratuito (ver README, "Publicar numa conta real").
- Sem ICMP: a Lambda não permite sockets raw (ADR 0003).
- O pacote da Lambda não tem dependências de terceiros, o que simplifica build e reduz o
  *cold start*; em troca, o cliente HTTP é o `urllib` da stdlib.
