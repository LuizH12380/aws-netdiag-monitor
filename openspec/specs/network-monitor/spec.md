# network-monitor Specification

## Purpose

Monitor de rede serverless: uma Lambda agendada pelo EventBridge checa alvos DNS e HTTP configuráveis, publica métricas por alvo no CloudWatch, escreve logs JSON estruturados e alimenta alarmes (falha consecutiva, latência alta, erro do monitor) que notificam um tópico SNS, além de um dashboard com o SLI de disponibilidade.

## Requirements

### Requirement: Configuração de alvos
The monitor SHALL load its targets from a JSON list where each target has a unique `name`, a `type` of `dns` or `http`, a `host` (dns) or `url` (http), and an optional `timeout` defaulting to 3 seconds; invalid configuration MUST be rejected before any check runs.

#### Scenario: Lista válida
- **WHEN** a configuração contém um alvo `dns` com `host` e um alvo `http` com `url`
- **THEN** os dois alvos são carregados com `timeout` de 3 segundos quando omitido

#### Scenario: Nome duplicado
- **WHEN** dois alvos têm o mesmo `name`
- **THEN** a configuração é rejeitada com erro que cita o nome repetido

#### Scenario: Tipo não suportado
- **WHEN** um alvo tem `type` igual a `icmp`
- **THEN** a configuração é rejeitada com erro informando os tipos suportados (`dns`, `http`)

### Requirement: Checagem DNS
The monitor SHALL resolve the host of each `dns` target and record success with the resolution latency in milliseconds when at least one address is returned, and failure with an error message otherwise.

#### Scenario: Resolução bem-sucedida
- **WHEN** o resolvedor devolve ao menos um endereço em 12 ms
- **THEN** o resultado é sucesso com latência de 12 ms e os endereços resolvidos

#### Scenario: Nome inexistente
- **WHEN** o resolvedor levanta erro de resolução
- **THEN** o resultado é falha com a mensagem do erro

### Requirement: Checagem HTTP
The monitor SHALL issue a GET request to the URL of each `http` target and MUST record success only when the response status equals `expected_status` (or is below 400 when `expected_status` is not set); timeouts and connection errors MUST be recorded as failures.

#### Scenario: Resposta esperada
- **WHEN** o servidor responde 200 em 80 ms e o alvo não define `expected_status`
- **THEN** o resultado é sucesso com latência de 80 ms e status 200

#### Scenario: Status inesperado
- **WHEN** o alvo espera 200 e o servidor responde 503
- **THEN** o resultado é falha com status 503 e erro citando o status esperado

#### Scenario: Timeout
- **WHEN** a requisição excede o `timeout` do alvo
- **THEN** o resultado é falha com erro de timeout

### Requirement: Isolamento de falhas entre alvos
The monitor SHALL check every configured target in each execution, and an unexpected exception while checking one target MUST NOT prevent the remaining targets from being checked.

#### Scenario: Exceção inesperada em um alvo
- **WHEN** a checagem do primeiro alvo levanta uma exceção não prevista
- **THEN** o primeiro alvo é registrado como falha e o segundo alvo é checado normalmente

### Requirement: Métricas no CloudWatch
The monitor SHALL publish, in namespace `NetDiagMonitor` with dimension `Target`, a `CheckSuccess` metric (1 or 0) for every target and a `CheckLatency` metric in milliseconds for every successful target, plus a `FailedTargets` count without dimensions once per execution.

#### Scenario: Um sucesso e uma falha
- **WHEN** uma execução tem um alvo com sucesso (50 ms) e um com falha
- **THEN** são publicados `CheckSuccess`=1 e `CheckLatency`=50 para o primeiro, `CheckSuccess`=0 para o segundo e `FailedTargets`=1

#### Scenario: Muitos alvos
- **WHEN** a execução gera mais de 20 pontos de métrica
- **THEN** os pontos são enviados em lotes de no máximo 20 por chamada

### Requirement: Logs estruturados
The monitor SHALL write one single-line JSON log event per check (with target, type, success, latency and error) and one summary event per execution with the totals of targets checked and failed.

#### Scenario: Log de checagem e resumo
- **WHEN** uma execução checa dois alvos e um falha
- **THEN** são escritas duas linhas JSON com `event` igual a `check` e uma com `event` igual a `summary`, `total` 2 e `failed` 1

### Requirement: Infraestrutura e alarmes
The infrastructure SHALL schedule the Lambda with an EventBridge rule, create per-target alarms for consecutive failures and high latency plus a Lambda error alarm, all notifying an SNS topic, and a CloudWatch dashboard; the Lambda role MUST only be allowed to write its own log group and put metrics in the `NetDiagMonitor` namespace.

#### Scenario: Alarmes por alvo
- **WHEN** a infraestrutura é aplicada com dois alvos
- **THEN** existem quatro alarmes de alvo (falha e latência para cada um) e um alarme de erro da Lambda, todos notificando o tópico SNS

#### Scenario: Execução agendada
- **WHEN** a infraestrutura é aplicada com o agendamento padrão
- **THEN** existe uma regra do EventBridge com `rate(5 minutes)` cujo alvo é a Lambda
