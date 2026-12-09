# Design: checagem TLS e burn rate lento

## Checagem TLS

- Adaptador `tls_handshake(host, port, timeout)`: reaproveita a conexão TCP com timeout total
  (resolução + tentativas em cada endereço com o tempo restante) e faz o handshake com
  `ssl.create_default_context()` (verificação de cadeia e de nome, SNI = `host`), com o tempo
  que sobrou. Devolve `TlsInfo(not_after)` lido de `getpeercert()["notAfter"]`
  (`ssl.cert_time_to_seconds`, UTC) e fecha a conexão sem enviar dados de aplicação.
- O contexto SSL é injetável: os testes do adaptador sobem um servidor TLS de loopback com
  certificado de uma CA de teste (`trustme`, só dependência de desenvolvimento) e confiam
  nessa CA; o teste de verificação usa o contexto padrão, que não confia nela.
- `check_tls` recebe o adaptador e o relógio por injeção, mais `now` (UTC) para calcular
  `days_to_expiry = (not_after - now) / 1 dia` (arredondado em 2 casas no log). Falhas de
  certificado (`ssl.SSLCertVerificationError`, subclasse de `OSError`) viram falha com a
  mensagem de verificação; timeout vira "timeout após Ns".
- **Por que exigir verificação:** um certificado vencido, autoassinado ou com nome errado
  quebra os clientes de verdade; tratar isso como falha alimenta o SLI e o alarme de falha
  imediatamente. A métrica de dias serve para o aviso **antes** disso.

## Métricas

Alvos `tls` publicam `CheckSuccess`, `CheckLatency` (conexão + handshake, mesma ordem de
grandeza de uma requisição HTTP, então o limiar de 1000 ms continua útil) e
`TlsCertDaysToExpiry` (Unit `None`: o CloudWatch não tem unidade "dias").

## Alarme de vencimento

`Minimum(TlsCertDaysToExpiry) < limiar` com `period` = intervalo de checagem e 1 período
avaliado: o valor só muda quando o certificado é trocado, não há ruído a filtrar. Dado
ausente = `notBreaching` (falha de handshake já é coberta pelo alarme de falha). Limiar padrão
de 14 dias: o Let's Encrypt renova com 30 dias de antecedência, então 14 dias significa que a
renovação automática já falhou por duas semanas.

## Burn rate lento (ticket)

Mesma fórmula e mesmo padrão da v0.2.0 (dois alarmes de metric math + composto AND), com
janelas de 360 min e 30 min e limiar 6: consome **5% do orçamento em 6 h**
(6 × 6 h / 720 h). Recursos separados (`slo_slow_burn_long`, `slo_slow_burn_short`,
`slo_slow_burn`) para não mudar os endereços nem os nomes dos alarmes do par rápido.

Validações: limiar × (1 − SLO) ≤ 1; janela curta inteira, menor que a longa e não menor que
o intervalo; janela longa lenta maior que a longa rápida e curta lenta maior que a curta
rápida (os nomes `burn-rate-<N>m` não podem colidir).

## Página × ticket

Novo tópico SNS `<prefixo>-tickets`. Notificam nele: `slo-slow-burn` e `cert-expiring`.
Continuam no tópico `alerts` (página): falha, latência, TCP lento, `slo-fast-burn` e erro da
Lambda. Integração com uma ferramenta de tickets fica para quem assina o tópico.

## LocalStack

O alvo `tls` de integração usa `localhost.localstack.cloud:4566`, cujo certificado a
LocalStack serve; o teste aceita sucesso (métrica de dias publicada) ou falha de verificação
(se a LocalStack estiver sem internet e cair no certificado autoassinado), e um alvo
`192.0.2.1:443` dá a falha determinística. Os alarmes de metric math e compostos são criados,
mas não avaliados pela LocalStack (ADR 0006).
