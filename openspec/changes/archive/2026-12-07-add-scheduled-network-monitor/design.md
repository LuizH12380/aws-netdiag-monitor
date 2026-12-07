# Design: monitor de rede agendado

## Visão geral

```
EventBridge (rate 5 min) ──▶ Lambda netdiag-monitor ──▶ alvos DNS/HTTP
                                 │
                                 ├─ PutMetricData ─▶ CloudWatch Metrics ─▶ Alarmes ─▶ SNS
                                 │                                  └────▶ Dashboard
                                 └─ stdout JSON ───▶ CloudWatch Logs
```

## Módulos (`src/netdiag_monitor/`)

| Módulo | Responsabilidade | I/O? |
|--------|------------------|------|
| `config.py` | Valida e normaliza a lista de alvos (JSON) | não |
| `checks.py` | `check_dns` / `check_http` / `run_checks` com resolvedor, cliente HTTP e relógio injetáveis | via dublês |
| `adapters.py` | Implementações reais: `getaddrinfo`, `urllib`, `time.perf_counter` | sim |
| `metrics.py` | `build_metric_data` (puro) e `publish_metrics` (lotes de 20 no cliente CloudWatch) | via cliente |
| `logs.py` | Serialização de eventos JSON de uma linha | não |
| `handler.py` | `lambda_handler`: compõe tudo; dependências reais por padrão | sim |

O núcleo é puro e testado com dublês; só `adapters.py` e o cliente boto3 tocam a rede
(padrão herdado do `netdiag-cli`, ADR 0005).

## Formato do alvo

```json
{"name": "example-http", "type": "http", "url": "https://example.com/", "timeout": 3, "expected_status": 200}
{"name": "example-dns", "type": "dns", "host": "example.com", "timeout": 2}
```

`name` deve ser único (vira a dimensão `Target`); `timeout` padrão de 3 s.

## Métricas

| Métrica | Unidade | Dimensões | Quando |
|---------|---------|-----------|--------|
| `CheckSuccess` | `None` (1 ou 0) | `Target` | sempre |
| `CheckLatency` | `Milliseconds` | `Target` | só em sucesso (falha por timeout distorceria a média) |
| `FailedTargets` | `Count` | — | uma vez por execução |

## Alarmes

- **Falha consecutiva** (`<prefix>-<alvo>-failing`): `Minimum(CheckSuccess) < 1` em
  **3 de 3** períodos de 5 min (`treat_missing_data = breaching`: ausência de dado também é
  falha — se a Lambda parar, o alarme dispara).
- **Latência alta** (`<prefix>-<alvo>-latency-high`): `Average(CheckLatency) > limiar`
  (padrão 1000 ms, configurável por alvo) em **2 de 3** períodos (`notBreaching` para dado
  ausente, pois falha já é coberta pelo outro alarme).
- **Erro da Lambda** (`<prefix>-lambda-errors`): `Sum(Errors) >= 1` em 1 período.

Todos com `alarm_actions` e `ok_actions` apontando para o tópico SNS.

## SLO de exemplo

SLI = `Average(CheckSuccess)` por alvo (fração de checagens bem-sucedidas). SLO = **99%** em
janela móvel de 30 dias. Com checagem a cada 5 min (8.640/mês), o orçamento de erro é de
~86 checagens com falha por mês por alvo (~7 h). O dashboard mostra o SLI diário.

## Decisões e trade-offs

- PutMetricData em vez de EMF: ADR 0004.
- Lambda sem dependências de terceiros: ADR 0001.
- Exceção ao publicar métricas **não** é engolida: a invocação falha e o alarme de erro da
  Lambda dispara. Já falha de um alvo nunca derruba a execução.
