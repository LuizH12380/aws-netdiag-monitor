# Proposta: checagem TCP e alarme de burn rate do SLO

## Por quê

Hoje o monitor só checa DNS e HTTP. Muitos serviços relevantes não falam HTTP (banco de
dados, SMTP, SSH, brokers), e o jeito portátil de saber se estão de pé, sem ICMP (ADR 0003),
é abrir uma conexão TCP. Além disso, o SLO de 99% existe só no dashboard: o alarme de falha
consecutiva avisa de quedas longas, mas não percebe um alvo instável que queima o orçamento
de erro aos poucos e intercaladamente. Os dois itens estavam no roadmap.

## O que muda

- Novo tipo de alvo `tcp` (`host` + `port` + `timeout`): sucesso se o *three-way handshake*
  completar dentro do timeout; latência = tempo de conexão.
- Nova métrica `TcpConnectTime` (ms, dimensão `Target`) publicada só para alvos `tcp` com
  sucesso, no lugar de `CheckLatency`; `CheckSuccess` continua para todos os tipos (o SLI é
  o mesmo).
- Novo alarme por alvo `tcp`: `<prefixo>-<alvo>-tcp-connect-slow` sobre `TcpConnectTime`
  (limiar `connect_threshold_ms` por alvo ou `default_tcp_connect_threshold_ms`); o alarme de
  latência genérico passa a existir só para alvos `dns`/`http`.
- Novo alarme de **burn rate** por alvo (multi-janela): um alarme composto
  `<prefixo>-<alvo>-slo-fast-burn` que dispara quando a taxa de consumo do orçamento de erro
  passa do limiar (padrão 14,4×) **ao mesmo tempo** na janela longa (60 min) e na curta
  (5 min). Pode ser desligado com `burn_rate_alarm_enabled = false`.
- Dashboard com widget de tempo de conexão TCP (quando houver alvos `tcp`) e widget de burn
  rate; README com a fórmula.

## Impacto

- Capability afetada: `network-monitor`.
- Código: `config.py`, `adapters.py`, `checks.py`, `metrics.py`; Terraform: `variables.tf`,
  `alarms.tf`, `dashboard.tf`, `outputs.tf`.
- Custo numa conta real: +2 alarmes padrão e +1 alarme composto por alvo (ver README).
- Compatível com configurações existentes (DNS/HTTP sem mudança de comportamento).
