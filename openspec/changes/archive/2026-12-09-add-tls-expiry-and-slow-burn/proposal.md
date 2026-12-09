# Proposta: checagem TLS (vencimento do certificado) e burn rate lento para tickets

## Por quê

Certificado vencido é uma das causas mais comuns (e mais evitáveis) de indisponibilidade: o
alvo `http` só percebe quando o certificado **já** venceu e a checagem começa a falhar. Falta
um aviso com dias de antecedência. Além disso, o burn rate da v0.2.0 tem só o par rápido
(1 h / 5 min, 14,4×), que pega incêndios; um alvo que consome o orçamento devagar (ex.: 10%
de falhas o dia inteiro) não dispara nada até o orçamento acabar. O *SRE Workbook* recomenda
um segundo par (6 h / 30 min, 6×) que abre um **ticket** em vez de acordar alguém. Os dois
itens estavam no roadmap.

## O que muda

- Novo tipo de alvo `tls` (`host`, `port` opcional com padrão 443, `timeout`): conexão TCP +
  *handshake* TLS com verificação de cadeia e de nome (SNI = `host`), dentro do timeout total.
  Sucesso se o handshake completar; latência = tempo de conexão + handshake.
- Nova métrica `TlsCertDaysToExpiry` (dias, com fração; dimensão `Target`) publicada para
  alvos `tls` com sucesso, além de `CheckLatency`.
- Novo alarme por alvo `tls`: `<prefixo>-<alvo>-cert-expiring` quando
  `Minimum(TlsCertDaysToExpiry) < limiar` (padrão 14 dias, `cert_expiry_threshold_days` por
  alvo). Certificado vencido ou inválido já falha o handshake e cai no alarme de falha.
- Novo par de janelas de burn rate por alvo: alarmes de metric math de 360 min e 30 min com
  limiar 6 e um composto `<prefixo>-<alvo>-slo-slow-burn` (AND). Configurável e desligável
  (`slow_burn_alarm_enabled`).
- Novo tópico SNS `<prefixo>-tickets` (assinatura opcional `ticket_email`) para alertas de
  **ticket**: o burn rate lento e o vencimento de certificado. O tópico `alerts` continua com
  os alertas de **página**.
- Dashboard com widget de dias até o vencimento (quando houver alvos `tls`), anotação do
  limiar lento no widget de burn rate e alarmes novos no widget de alarmes.

## Impacto

- Capability afetada: `network-monitor`.
- Código: `config.py`, `adapters.py`, `checks.py`, `metrics.py`, `handler.py`; Terraform:
  `variables.tf`, `main.tf`, `alarms.tf`, `dashboard.tf`, `outputs.tf`.
- Custo numa conta real: +2 alarmes padrão e +1 composto por alvo (burn lento), +1 alarme e
  +1 métrica por alvo `tls`, +1 tópico SNS (ver README).
- Compatível com configurações existentes; nomes e regras dos alarmes da v0.2.0 não mudam.
