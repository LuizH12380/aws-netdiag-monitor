## ADDED Requirements

### Requirement: Checagem TLS
The monitor SHALL, for each `tls` target, open a TCP connection to `host:port` and complete a TLS handshake verifying the certificate chain and the host name (SNI equal to `host`) within the target `timeout`, recording success with the connection plus handshake time in milliseconds and the days until the certificate `notAfter`; untrusted, expired or mismatched certificates, refused connections and timeouts MUST be recorded as failures.

#### Scenario: Certificado válido
- **WHEN** o handshake com `example.com:443` completa em 40 ms e o certificado vence em 30 dias e 12 horas
- **THEN** o resultado é sucesso com latência de 40 ms, porta 443 e `days_to_expiry` igual a 30,5 no detalhe

#### Scenario: Certificado não confiável
- **WHEN** o servidor apresenta um certificado de uma CA não confiável
- **THEN** o resultado é falha com a mensagem de verificação do certificado e sem latência

#### Scenario: Timeout do handshake
- **WHEN** a conexão e o handshake não completam dentro do `timeout` do alvo
- **THEN** o resultado é falha com erro de timeout

### Requirement: Alarme de vencimento do certificado
The infrastructure SHALL create, for each `tls` target, an alarm `<prefix>-<target>-cert-expiring` that goes to ALARM when `Minimum(TlsCertDaysToExpiry)` is below the target `cert_expiry_threshold_days` or the default of 14 days, treating missing data as not breaching and notifying the tickets SNS topic.

#### Scenario: Limiar padrão e por alvo
- **WHEN** a infraestrutura é aplicada com um alvo `tls` sem limiar e outro com `cert_expiry_threshold_days` igual a 30
- **THEN** existem dois alarmes `cert-expiring` sobre `TlsCertDaysToExpiry` com limiares 14 e 30 notificando o tópico de tickets

### Requirement: Alarme de burn rate lento do SLO
The infrastructure SHALL create, for each target when `slow_burn_alarm_enabled` is true, two metric math alarms computing the error budget burn rate over a long window (default 360 minutes) and a short window (default 30 minutes), and one composite alarm `<prefix>-<target>-slo-slow-burn` that MUST go to ALARM only when both windows are at or above the slow burn threshold (default 6); only the composite alarm SHALL notify, and it MUST notify the tickets SNS topic instead of the paging topic.

#### Scenario: Par lento para ticket
- **WHEN** a infraestrutura é aplicada com o SLO padrão de 99% e um alvo
- **THEN** existem alarmes de janela de 21600 s e 1800 s com limiar 6 e um composto `ALARM(360m) AND ALARM(30m)` que notifica só o tópico de tickets

#### Scenario: Janelas lentas colidindo com as rápidas
- **WHEN** a janela longa lenta não é maior que a janela longa rápida
- **THEN** o plano é rejeitado pela validação de variáveis

#### Scenario: Burn rate lento desligado
- **WHEN** `slow_burn_alarm_enabled` é falso
- **THEN** nenhum alarme do par lento é criado e o par rápido continua

## MODIFIED Requirements

### Requirement: Configuração de alvos
The monitor SHALL load its targets from a JSON list where each target has a unique `name`, a `type` of `dns`, `http`, `tcp` or `tls`, a `host` (dns), a `url` (http), a `host` and `port` between 1 and 65535 (tcp) or a `host` and an optional `port` defaulting to 443 (tls), and an optional `timeout` defaulting to 3 seconds; invalid configuration MUST be rejected before any check runs.

#### Scenario: Lista válida
- **WHEN** a configuração contém um alvo `dns` com `host` e um alvo `http` com `url`
- **THEN** os dois alvos são carregados com `timeout` de 3 segundos quando omitido

#### Scenario: Alvo TCP válido
- **WHEN** a configuração contém um alvo `tcp` com `host` igual a `example.com` e `port` igual a 443
- **THEN** o alvo é carregado com host, porta e `timeout` de 3 segundos

#### Scenario: Porta TCP inválida
- **WHEN** um alvo `tcp` não tem `port` ou tem `port` fora de 1-65535
- **THEN** a configuração é rejeitada com erro que cita `port`

#### Scenario: Alvo TLS com porta padrão
- **WHEN** a configuração contém um alvo `tls` com `host` igual a `example.com` e sem `port`
- **THEN** o alvo é carregado com porta 443 e `timeout` de 3 segundos

#### Scenario: Nome duplicado
- **WHEN** dois alvos têm o mesmo `name`
- **THEN** a configuração é rejeitada com erro que cita o nome repetido

#### Scenario: Tipo não suportado
- **WHEN** um alvo tem `type` igual a `icmp`
- **THEN** a configuração é rejeitada com erro informando os tipos suportados (`dns`, `http`, `tcp`, `tls`)

### Requirement: Métricas no CloudWatch
The monitor SHALL publish, in namespace `NetDiagMonitor` with dimension `Target`, a `CheckSuccess` metric (1 or 0) for every target, a `CheckLatency` metric in milliseconds for every successful `dns`, `http` or `tls` target, a `TcpConnectTime` metric in milliseconds for every successful `tcp` target and a `TlsCertDaysToExpiry` metric for every successful `tls` target, plus a `FailedTargets` count without dimensions once per execution.

#### Scenario: Um sucesso e uma falha
- **WHEN** uma execução tem um alvo com sucesso (50 ms) e um com falha
- **THEN** são publicados `CheckSuccess`=1 e `CheckLatency`=50 para o primeiro, `CheckSuccess`=0 para o segundo e `FailedTargets`=1

#### Scenario: Alvo TCP com sucesso
- **WHEN** um alvo `tcp` conecta em 15 ms
- **THEN** são publicados `CheckSuccess`=1 e `TcpConnectTime`=15 para ele, e nenhum `CheckLatency`

#### Scenario: Alvo TLS com sucesso
- **WHEN** um alvo `tls` completa o handshake em 40 ms com certificado que vence em 30,5 dias
- **THEN** são publicados `CheckSuccess`=1, `CheckLatency`=40 e `TlsCertDaysToExpiry`=30,5 para ele

#### Scenario: Muitos alvos
- **WHEN** a execução gera mais de 20 pontos de métrica
- **THEN** os pontos são enviados em lotes de no máximo 20 por chamada

### Requirement: Infraestrutura e alarmes
The infrastructure SHALL schedule the Lambda with an EventBridge rule, create per-target alarms for consecutive failures, high latency for `dns`, `http` and `tls` targets and slow TCP connection (`TcpConnectTime`) for `tcp` targets, plus a Lambda error alarm, all notifying the paging SNS topic, a separate tickets SNS topic for non-urgent alerts, and a CloudWatch dashboard; the Lambda role MUST only be allowed to write its own log group and put metrics in the `NetDiagMonitor` namespace.

#### Scenario: Alarmes por alvo
- **WHEN** a infraestrutura é aplicada com dois alvos `dns`/`http`
- **THEN** existem quatro alarmes de alvo (falha e latência para cada um) e um alarme de erro da Lambda, todos notificando o tópico SNS de página

#### Scenario: Execução agendada
- **WHEN** a infraestrutura é aplicada com o agendamento padrão
- **THEN** existe uma regra do EventBridge com `rate(5 minutes)` cujo alvo é a Lambda

#### Scenario: Alarme próprio do alvo TCP
- **WHEN** a infraestrutura é aplicada com um alvo `tcp` com `connect_threshold_ms` igual a 200
- **THEN** existe o alarme `<prefixo>-<alvo>-tcp-connect-slow` sobre `TcpConnectTime` com limiar 200 e não existe alarme de `CheckLatency` para esse alvo

#### Scenario: Tópico de tickets
- **WHEN** a infraestrutura é aplicada com `ticket_email` preenchido
- **THEN** existe o tópico `<prefixo>-tickets` com uma assinatura de e-mail, separado do tópico de alertas
