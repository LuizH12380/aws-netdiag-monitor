# Changelog

Todas as mudanças relevantes deste projeto ficam registradas aqui.

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto
usa [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.3.0] - 2026-12-09

### Adicionado

- Novo tipo de alvo `tls` (`host`, `port` padrão 443, `timeout`): conexão TCP + handshake TLS
  com verificação de cadeia e de nome (SNI = `host`), no mesmo timeout total. Certificado
  inválido, vencido ou com nome errado é falha.
- Métrica `TlsCertDaysToExpiry` (dias com fração, dimensão `Target`) para alvos `tls`, além de
  `CheckLatency` (conexão + handshake); `days_to_expiry` e `not_after` nos logs.
- Alarme `<prefixo>-<alvo>-cert-expiring` (`Minimum(TlsCertDaysToExpiry) < 14` dias,
  `cert_expiry_threshold_days` por alvo ou `default_cert_expiry_threshold_days`).
- Segundo par de burn rate (ticket): alarmes de metric math de 360 e 30 min com limiar 6 e
  composto `<prefixo>-<alvo>-slo-slow-burn` (AND). Variáveis `slow_burn_*`, desligável.
- Tópico SNS `<prefixo>-tickets` (assinatura opcional `ticket_email`) para os alertas de
  ticket (burn rate lento e vencimento de certificado); output `ticket_topic_arn`.
- Widget de dias até o vencimento no dashboard e anotação do limiar lento no de burn rate.
- ADR 0007 e change OpenSpec `add-tls-expiry-and-slow-burn` (arquivada); `trustme` como
  dependência de desenvolvimento (CA de teste para o servidor TLS de loopback).

### Alterado

- `composite_alarm_names` passa a listar os compostos rápidos e lentos.
- O alarme `latency-high` vale também para alvos `tls`.
- Custo estimado numa conta real sobe para ~US$ 2,30/mês com 2 alvos (ver README).
- CI: `astral-sh/setup-uv` v7 (Dependabot).

## [0.2.0] - 2026-12-07

### Adicionado

- Novo tipo de alvo `tcp` (`host` + `port` + `timeout`): abre e fecha uma conexão sem enviar
  dados, com timeout total (resolução + tentativas em cada endereço com o tempo restante).
- Métrica `TcpConnectTime` (ms, dimensão `Target`) para alvos `tcp` e alarme próprio
  `<prefixo>-<alvo>-tcp-connect-slow` (limiar padrão 300 ms, `connect_threshold_ms` por alvo).
- Alarme de **burn rate** multi-janela do SLO por alvo: dois alarmes de metric math
  (`(1 - SLI) / (1 - SLO)` em 60 min e 5 min, limiar 14,4) e um alarme composto
  `<prefixo>-<alvo>-slo-fast-burn` (AND) que notifica o SNS. Configurável e desligável.
- Widgets de burn rate e de tempo de conexão TCP no dashboard; output `composite_alarm_names`.
- ADR 0006, change OpenSpec `add-tcp-check-and-slo-burn-rate` (arquivada) e spec viva
  atualizada.
- README com destaques, fórmula do burn rate e saída real; `CHANGELOG.md`, `SECURITY.md`,
  Dependabot (uv, Terraform, GitHub Actions) e templates de issue/PR.

### Alterado

- O alarme `latency-high` (`CheckLatency`) passa a existir só para alvos `dns` e `http`.
- `slo_target_percent` agora alimenta os alarmes de burn rate e é validado (0 < SLO < 100).

### Corrigido

- Teste de conexão recusada não depende mais de a porta 9 estar livre na máquina.
- Teste de integração: o `terraform destroy` roda mesmo se o `apply` falhar no meio, e as
  asserções de métricas toleram uma execução agendada extra durante o teste.

## [0.1.0] - 2026-12-07

### Adicionado

- Lambda Python 3.13 agendada pelo EventBridge com checagens `dns` e `http` configuráveis
  (`TARGETS_JSON`), validação da configuração e isolamento de falhas entre alvos.
- Métricas `CheckSuccess`, `CheckLatency` e `FailedTargets` via `PutMetricData` e logs JSON
  estruturados (um por checagem + resumo).
- Terraform: Lambda, IAM de menor privilégio, grupo de logs, regra agendada, alarmes (falha
  consecutiva com dado ausente como falha, latência alta, erro da Lambda), SNS e dashboard;
  provider configurável para LocalStack ou conta real.
- `terraform test` com `mock_provider`, integração ponta a ponta na LocalStack 4.9 e CI no
  GitHub Actions.
- ADRs 0001 a 0005, change OpenSpec `add-scheduled-network-monitor` (arquivada) e README com
  SLO de exemplo e roteiro para conta real.

[Não lançado]: https://github.com/LuizH12380/aws-netdiag-monitor/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/LuizH12380/aws-netdiag-monitor/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/LuizH12380/aws-netdiag-monitor/compare/7c6a595...v0.2.0
[0.1.0]: https://github.com/LuizH12380/aws-netdiag-monitor/commits/7c6a595
