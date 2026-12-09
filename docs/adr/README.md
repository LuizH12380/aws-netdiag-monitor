# Architecture Decision Records

Decisões de arquitetura no formato [MADR](https://adr.github.io/madr/) (versão curta).

| # | Decisão | Status | Data |
|---|---------|--------|------|
| [0001](0001-escolha-de-stack.md) | Escolha de stack (Lambda Python + EventBridge + CloudWatch + SNS + Terraform) | Aceito | 2026-12-07 |
| [0002](0002-localstack-vs-conta-real.md) | LocalStack para desenvolvimento e CI; conta real como opção | Aceito | 2026-12-07 |
| [0003](0003-sem-icmp-na-lambda.md) | Sem ICMP na Lambda: checagens DNS e HTTP | Aceito | 2026-12-07 |
| [0004](0004-putmetricdata-vs-emf.md) | Métricas via PutMetricData (e não EMF) | Aceito | 2026-12-07 |
| [0005](0005-reuso-do-netdiag-cli.md) | Copiar a lógica mínima do netdiag-cli em vez de usá-lo como dependência | Aceito | 2026-12-07 |
| [0006](0006-tcp-e-burn-rate.md) | Checagem TCP com métrica própria e burn rate multi-janela com alarme composto | Aceito | 2026-12-07 |
| [0007](0007-tls-e-burn-rate-lento.md) | Checagem TLS com métrica de dias e burn rate lento num tópico de tickets | Aceito | 2026-12-09 |
