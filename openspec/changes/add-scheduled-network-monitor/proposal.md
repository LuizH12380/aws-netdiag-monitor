# Proposta: monitor de rede agendado com observabilidade no CloudWatch

## Por quê

Checar alvos de rede "na mão" (ou com o `netdiag-cli` rodando no notebook) não dá histórico,
não avisa ninguém quando algo cai e não permite falar em objetivo de nível de serviço (SLO).
Queremos um monitor **serverless**, barato, descrito como código, cuja saída seja
observabilidade de verdade: métricas por alvo, logs estruturados, alarmes que notificam e um
dashboard.

## O que muda

- Nova Lambda Python 3.13 que lê uma lista de alvos (variável de ambiente `TARGETS_JSON`),
  executa checagens **DNS** e **HTTP** (sem ICMP — ADR 0003) e, para cada alvo:
  - publica no CloudWatch (namespace `NetDiagMonitor`, dimensão `Target`) as métricas
    `CheckSuccess` (1/0) e `CheckLatency` (ms, só em sucesso) via `PutMetricData` (ADR 0004);
  - escreve um log JSON por checagem e um log JSON de resumo da execução.
- Métrica agregada `FailedTargets` (quantidade de alvos com falha na execução).
- Terraform que cria: Lambda + IAM de menor privilégio + grupo de logs com retenção, regra
  agendada do EventBridge, tópico SNS (assinatura por e-mail opcional), alarmes por alvo
  (falha consecutiva e latência alta) e de erro da Lambda, e um dashboard do CloudWatch.
- Provider configurável para LocalStack ou conta real (ADR 0002).

## Fora do escopo

- ICMP, traceroute e checagem TCP connect (roadmap).
- Notificação real por e-mail na LocalStack (o SNS é criado; a entrega não é testada).
- Alarme de *burn rate* do SLO (o SLO é documentado e exibido no dashboard).

## Impacto

- Nova capability `network-monitor`.
- Código em `src/netdiag_monitor/`, infraestrutura em `infra/`, testes em `tests/` e
  `infra/tests/`.
