# aws-netdiag-monitor

[![CI](https://github.com/LuizH12380/aws-netdiag-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/LuizH12380/aws-netdiag-monitor/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LuizH12380/aws-netdiag-monitor)](https://github.com/LuizH12380/aws-netdiag-monitor/releases)
[![Licença](https://img.shields.io/github/license/LuizH12380/aws-netdiag-monitor)](LICENSE)
![Python](https://img.shields.io/badge/python-3.13-blue?logo=python&logoColor=white)
![Terraform](https://img.shields.io/badge/terraform-1.17-7B42BC?logo=terraform&logoColor=white)
![LocalStack](https://img.shields.io/badge/localstack-4.9-2BBBAD)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

Monitor de rede **serverless** com observabilidade no **CloudWatch**. Uma regra agendada do
**EventBridge** dispara, a cada 5 minutos, uma **Lambda Python** que checa uma lista
configurável de alvos (**DNS**, **HTTP** e **TCP**), publica **métricas customizadas** por
alvo (sucesso/falha e latência), escreve **logs JSON estruturados** e alimenta **alarmes**
(falha consecutiva, latência alta, conexão TCP lenta, **burn rate do SLO**, erro do próprio
monitor) que notificam um tópico **SNS**, além de um **dashboard** — tudo em **Terraform**.

Roda inteiro na **LocalStack** (sem conta AWS) e está pronto para uma conta real.

## Destaques

- **SLO com burn rate multi-janela**: alarme composto `ALARM(1 h) AND ALARM(5 min)` sobre
  `(1 − SLI) / (1 − SLO)`, no padrão do *SRE Workbook* ([fórmula](#slo-e-burn-rate)).
- **Três tipos de checagem** (DNS, HTTP, TCP connect) com timeout total e métricas próprias.
- **Alarmes que pensam no sistema**: ausência de dados conta como falha; o monitor tem o
  próprio alarme de erro.
- **Infra testada em duas camadas**: `terraform test` com `mock_provider` (19 cenários, sem
  nuvem) e integração ponta a ponta na LocalStack (apply → invocar → conferir → destroy) no CI.
- **Requisitos antes do código**: changes [OpenSpec](openspec/) com cenários, TDD (`test:`
  antes de `feat:` no histórico) e [6 ADRs](docs/adr/README.md).
- **Pronto para conta real**: IAM de menor privilégio, tags padrão e estimativa de custo.

## Por que existe

Projeto de portfólio para exercitar **observabilidade** e **pensamento sistêmico**:

- **Métricas, logs e alarmes como produto.** Cada checagem vira um ponto `CheckSuccess`
  (1/0) e `CheckLatency` (ms) com dimensão `Target`; cada execução gera um log JSON por alvo
  e um resumo. Os alarmes pensam no sistema, não só no alvo: **ausência de dados também é
  falha** (se o monitor parar, o alarme dispara) e o monitor tem seu próprio alarme de erro.
- **SLO, orçamento de erro e burn rate** documentados, alarmados e visíveis no dashboard.
- **Requisitos primeiro (OpenSpec) e TDD.** A funcionalidade nasceu como uma change em
  [`openspec/`](openspec/) e cada cenário virou teste antes do código (no histórico, `test:`
  vem antes de `feat:`). Os testes unitários **nunca acessam a rede externa**.
- **Infra testável sem nuvem.** `terraform test` com `mock_provider` verifica alarmes, IAM,
  agendamento e dashboard; a integração aplica tudo de verdade na LocalStack.
- **Decisões registradas** em [ADRs](docs/adr/README.md): sem ICMP na Lambda, PutMetricData
  vs EMF, LocalStack vs conta real, reuso do [netdiag-cli](https://github.com/LuizH12380/netdiag-cli),
  TCP com métrica própria e burn rate com alarme composto.

## Arquitetura

```mermaid
flowchart LR
    EB["EventBridge<br/>rate(5 minutes)"] -->|invoca| L["Lambda netdiag-monitor<br/>Python 3.13"]
    L -->|DNS getaddrinfo| D[(alvos DNS)]
    L -->|HTTP GET| H[(alvos HTTP)]
    L -->|TCP connect| T[(alvos TCP)]
    L -->|PutMetricData<br/>NetDiagMonitor| M["CloudWatch Metrics<br/>CheckSuccess / CheckLatency /<br/>TcpConnectTime / FailedTargets"]
    L -->|stdout JSON| LG["CloudWatch Logs<br/>/aws/lambda/netdiag-monitor-dev"]
    M --> A1["Alarme: falha consecutiva<br/>(por alvo)"]
    M --> A2["Alarme: latência alta (dns/http)<br/>ou conexão TCP lenta (tcp)"]
    M --> BL["Burn rate 60 min<br/>(metric math)"]
    M --> BS["Burn rate 5 min<br/>(metric math)"]
    BL & BS --> A4["Alarme composto<br/>slo-fast-burn (AND)"]
    LM["AWS/Lambda Errors"] --> A3["Alarme: erro do monitor"]
    A1 & A2 & A3 & A4 -->|ALARM / OK| SNS["SNS netdiag-monitor-dev-alerts"]
    SNS -.->|opcional| E["e-mail"]
    M --> DB["Dashboard CloudWatch<br/>(SLI, latência, burn rate, alarmes)"]
    LM --> DB
```

### Métricas e alarmes

| Métrica (namespace `NetDiagMonitor`) | Unidade | Dimensão | Quando |
|---|---|---|---|
| `CheckSuccess` | 1 ou 0 | `Target` | toda checagem |
| `CheckLatency` | ms | `Target` | sucesso de alvo `dns`/`http` |
| `TcpConnectTime` | ms | `Target` | sucesso de alvo `tcp` |
| `FailedTargets` | Count | — | uma vez por execução |

| Alarme | Regra | Dado ausente |
|---|---|---|
| `<prefixo>-<alvo>-failing` | `Minimum(CheckSuccess) < 1` em 3 de 3 períodos de 5 min | **breaching** (monitor parado = falha) |
| `<prefixo>-<alvo>-latency-high` (dns/http) | `Average(CheckLatency) > limiar` (padrão 1000 ms, por alvo) em 2 de 3 | notBreaching |
| `<prefixo>-<alvo>-tcp-connect-slow` (tcp) | `Average(TcpConnectTime) > limiar` (padrão 300 ms, por alvo) em 2 de 3 | notBreaching |
| `<prefixo>-<alvo>-slo-fast-burn` (composto) | `ALARM(burn-rate-60m) AND ALARM(burn-rate-5m)`, ver abaixo | — |
| `<prefixo>-lambda-errors` | `Sum(AWS/Lambda Errors) >= 1` em 1 período | notBreaching |

Todos notificam o tópico SNS em `ALARM` e em `OK`, exceto os alarmes de janela
`burn-rate-60m`/`burn-rate-5m`, que só alimentam o composto.

## SLO e burn rate

| Item | Definição |
|---|---|
| **SLI** | fração de checagens bem-sucedidas de um alvo = `Average(CheckSuccess)` |
| **SLO** | **99%** por alvo em janela móvel de **30 dias** (`slo_target_percent`) |
| **Volume** | 1 checagem a cada 5 min → 8.640 checagens/mês por alvo |
| **Orçamento de erro** | 1% = **~86 checagens com falha/mês** (~7 h de indisponibilidade) |
| **Política** | o alarme de falha consecutiva (15 min) consome ~3 checagens do orçamento antes de avisar; se o orçamento do mês acabar, mudanças no alvo param até a causa ser tratada |

O dashboard mostra o SLI do período selecionado (widget *single value*, use 30 dias) e o
burn rate da janela longa por alvo.

### Alarme de burn rate (multi-janela)

O alarme de falha consecutiva só vê quedas contínuas. Um alvo que falha de forma
intercalada (1 checagem em cada 4, por exemplo) nunca o dispara, mas queima o orçamento do mês
em poucos dias. O **burn rate** mede a velocidade desse consumo:

```text
                 taxa de erro na janela       1 − Average(CheckSuccess) na janela
burn_rate(w) = ------------------------- = --------------------------------------
                 orçamento de erro                       1 − SLO

fração do orçamento consumida em w = burn_rate(w) × w / 30 dias
```

| Burn rate | Significado (SLO 99%, 30 dias) |
|---|---|
| 1 | consome o orçamento exatamente em 30 dias |
| 14,4 | consome **2% do orçamento em 1 h** (14,4 × 1 h / 720 h); esgota em ~2 dias |
| 100 | 100% de falha: esgota em 7,2 h |

Implementação (por alvo, [ADR 0006](docs/adr/0006-tcp-e-burn-rate.md)):

- `<prefixo>-<alvo>-burn-rate-60m`: metric math `(1 - success) * 100 / (100 - 99)` com
  `success = Average(CheckSuccess)` em período de 3600 s, `>= 14.4`;
- `<prefixo>-<alvo>-burn-rate-5m`: a mesma expressão com período de 300 s;
- `<prefixo>-<alvo>-slo-fast-burn`: alarme composto `ALARM(60m) AND ALARM(5m)`, o único que
  notifica. A janela longa garante que o consumo é relevante; a curta, que ainda está
  acontecendo (o alarme volta a OK poucos minutos depois da correção).

Com checagens a cada 5 min, a janela de 1 h tem 12 pontos: o alarme dispara quando 2 ou mais
falham na última hora **e** a última checagem falhou. Variáveis: `burn_rate_threshold`
(14.4), `burn_rate_long_window_minutes` (60), `burn_rate_short_window_minutes` (5),
`burn_rate_alarm_enabled` (true). O Terraform rejeita combinações impossíveis (limiar ×
orçamento > 1, janela curta ≥ longa ou menor que o intervalo de checagem).

## Instalação

Requisitos: Python 3.13 com [uv](https://docs.astral.sh/uv/), Terraform ≥ 1.9 (testado com
1.17), Docker (para a LocalStack).

```bash
git clone https://github.com/LuizH12380/aws-netdiag-monitor.git
cd aws-netdiag-monitor
uv sync
```

## Testes

```bash
# unitários (sem rede externa: dublês + moto) e lint
uv run pytest
uv run ruff check . && uv run ruff format --check .

# testes do plano Terraform sem nuvem (mock_provider)
terraform -chdir=infra init -backend=false && terraform -chdir=infra test

# integração na LocalStack: apply → invocar → métricas/logs/alarmes/dashboard → destroy
docker run -d --name localstack -p 127.0.0.1:4566:4566 \
  -v /var/run/docker.sock:/var/run/docker.sock localstack/localstack:4.9
LOCALSTACK_ENDPOINT=http://localhost:4566 uv run pytest -m integration -v
docker stop localstack
```

A integração usa só alvos locais (`localhost`, a própria LocalStack via
`localhost.localstack.cloud:4566` e o endereço não roteável `192.0.2.1`), então também não
depende da internet. Os testes AWS usam **boto3** (não é preciso AWS CLI/awslocal).

## Uso (na LocalStack)

```bash
docker run -d --name localstack -p 127.0.0.1:4566:4566 \
  -v /var/run/docker.sock:/var/run/docker.sock localstack/localstack:4.9

cd infra
terraform init
terraform apply -var use_localstack=true \
  -var 'targets=[{"name":"local-dns","type":"dns","host":"localhost"},
                 {"name":"localstack-tcp","type":"tcp","host":"localhost.localstack.cloud","port":4566},
                 {"name":"blackhole-tcp","type":"tcp","host":"192.0.2.1","port":443,"timeout":1}]'
```

(`localhost.localstack.cloud` resolve, dentro do container da Lambda, para a própria
LocalStack; `192.0.2.1` é um endereço de documentação, não roteável.)

Invocando a Lambda (com boto3, credenciais `test`/`test`):

```python
import json

import boto3

lam = boto3.client(
    "lambda",
    endpoint_url="http://localhost:4566",
    region_name="us-east-1",
    aws_access_key_id="test",
    aws_secret_access_key="test",
)
print(json.loads(lam.invoke(FunctionName="netdiag-monitor-dev")["Payload"].read()))
```

Saída real (de uma execução em 2026-12-07 na LocalStack 4.9, quebras de linha adicionadas) e
os logs JSON correspondentes no CloudWatch Logs:

```json
{"level": "WARNING", "event": "summary", "total": 3, "failed": 1,
 "failed_targets": ["blackhole-tcp"], "duration_ms": 1024.4,
 "results": [
   {"target": "local-dns", "type": "dns", "ok": true, "latency_ms": 19.467, "error": null,
    "addresses": ["::1", "127.0.0.1"]},
   {"target": "localstack-tcp", "type": "tcp", "ok": true, "latency_ms": 3.971, "error": null,
    "port": 4566},
   {"target": "blackhole-tcp", "type": "tcp", "ok": false, "latency_ms": null,
    "error": "timeout após 1s", "port": 443}]}
```

```text
{"level":"INFO","event":"check","target":"local-dns","type":"dns","ok":true,"latency_ms":19.467,"error":null,"addresses":["::1","127.0.0.1"]}
{"level":"INFO","event":"check","target":"localstack-tcp","type":"tcp","ok":true,"latency_ms":3.971,"error":null,"port":4566}
{"level":"WARNING","event":"check","target":"blackhole-tcp","type":"tcp","ok":false,"latency_ms":null,"error":"timeout após 1s","port":443}
{"level":"WARNING","event":"summary","total":3,"failed":1,"failed_targets":["blackhole-tcp"],"duration_ms":1024.4}
```

Estado dos alarmes logo depois (`describe_alarms`, recorte): a LocalStack levou
`netdiag-monitor-dev-blackhole-tcp-failing` para `ALARM` e manteve em `OK` os alarmes de falha,
latência e conexão TCP dos alvos saudáveis. Os alarmes de burn rate foram criados com a regra
esperada, mas ficam em `INSUFFICIENT_DATA` porque a LocalStack não avalia metric math:

```text
netdiag-monitor-dev-local-dns-slo-fast-burn ALARM("netdiag-monitor-dev-local-dns-burn-rate-60m") AND ALARM("netdiag-monitor-dev-local-dns-burn-rate-5m")
netdiag-monitor-dev-local-dns-burn-rate-60m [3600, '(1 - success) * 100 / (100 - 99)'] 14.4
netdiag-monitor-dev-local-dns-burn-rate-5m ['(1 - success) * 100 / (100 - 99)', 300] 14.4
```

Para remover: `terraform destroy -var use_localstack=true ...` (mesmas variáveis).

### Configuração dos alvos

```hcl
targets = [
  { name = "example-com-dns",  type = "dns",  host = "example.com" },
  { name = "example-com-http", type = "http", url = "https://example.com/", expected_status = 200,
    timeout = 3, latency_threshold_ms = 800 },
  { name = "example-com-443",  type = "tcp",  host = "example.com", port = 443,
    timeout = 2, connect_threshold_ms = 200 },
]
```

- `dns`: sucesso se `getaddrinfo` devolver ao menos um endereço; latência = tempo de resolução.
- `http`: `GET` sem seguir redirecionamentos; sucesso se o status for `expected_status` (ou
  < 400 quando omitido); latência = tempo até a resposta.
- `tcp`: abre e fecha uma conexão com `host:port` sem enviar dados; sucesso se o handshake
  completar dentro do `timeout` (limite **total**: resolução + tentativa em cada endereço
  com o tempo que sobrou); publica `TcpConnectTime` (inclui a resolução do nome; use um IP
  literal para medir só o handshake).
- **ICMP não é suportado**: a Lambda não permite sockets raw ([ADR 0003](docs/adr/0003-sem-icmp-na-lambda.md)).

Outras variáveis: `check_interval_minutes` (5), `failure_evaluation_periods` (3),
`default_latency_threshold_ms` (1000), `default_tcp_connect_threshold_ms` (300),
`slo_target_percent` (99), variáveis de burn rate (acima), `alarm_email`, `schedule_enabled`, `log_retention_days`
(14), `lambda_timeout_seconds` (60 — as checagens são sequenciais), `env`, `project_name`.

## Publicar numa conta real

> Não há conta AWS neste projeto; este roteiro deixa o código pronto para quando houver.

1. **Pré-requisitos:** conta AWS com MFA no root, usuário/role IAM para o Terraform,
   credenciais via `aws configure sso` ou variáveis de ambiente (nunca no repositório).
2. **Alerta de orçamento antes de tudo:** crie um AWS Budget de US$ 1–5/mês com alerta por
   e-mail (Billing → Budgets).
3. **Aplicar** (o padrão é `use_localstack = false`):
   ```bash
   cd infra
   terraform init
   terraform apply -var 'alarm_email=voce@example.com'   # confirme a assinatura no e-mail
   ```
   Recomendado: backend remoto (S3 com versionamento e lock nativo) em vez do estado local.
4. **Remover tudo:** `terraform destroy` (mesmas variáveis).

**Estimativa de custo** (us-east-1, 2 alvos, a cada 5 min):

| Item | Uso/mês | Nível gratuito | Custo estimado |
|---|---|---|---|
| Lambda (128 MB, ~1,5 s) | 8.640 invocações, ~1.700 GB-s | 1 M invocações / 400.000 GB-s | US$ 0 |
| EventBridge (regra agendada) | 8.640 eventos | eventos agendados não são cobrados | US$ 0 |
| CloudWatch métricas customizadas | 5 métricas (2×2 + `FailedTargets`) | 10 métricas | US$ 0 |
| CloudWatch alarmes padrão | 9 (falha, latência e 2 janelas de burn rate por alvo + erro da Lambda) | 10 métricas de alarme | US$ 0 |
| CloudWatch alarmes compostos | 2 (burn rate, um por alvo) | não há | US$ 1,00 (US$ 0,50 cada) |
| CloudWatch dashboard | 1 | 3 dashboards | US$ 0 |
| PutMetricData | 8.640 chamadas | 1 M requisições de API | US$ 0 |
| CloudWatch Logs | < 50 MB | 5 GB | US$ 0 |
| SNS (e-mail) | poucas notificações | 1.000 e-mails | US$ 0 |

Total estimado: **~US$ 1/mês**, só dos alarmes compostos; com `burn_rate_alarm_enabled =
false` volta a US$ 0. Fora do nível gratuito, cada alvo extra custa ~US$ 0,60/mês (2 métricas
a US$ 0,30) + US$ 0,40 (4 alarmes padrão a US$ 0,10) + US$ 0,50 (1 composto). Confira sempre
a página de preços atual.

## Diferenças entre LocalStack e AWS

- Tudo que este projeto usa (Lambda, EventBridge, CloudWatch métricas/alarmes/dashboard,
  Logs, SNS, IAM) é **criado** na LocalStack 4.9 gratuita, então não há recurso validado só
  com `mock_provider`; o `terraform test` existe para testar o plano rapidamente, sem Docker.
- A LocalStack **não avalia** alarmes de metric math nem compostos (registra "alarm
  configuration not yet supported"): os de burn rate ficam em `INSUFFICIENT_DATA`. A
  integração confere expressão, períodos e regra; o disparo só é observável numa conta real.
- A LocalStack não envia e-mail do SNS e não aplica políticas IAM por padrão.
- **Contorno de bug:** na LocalStack 4.9, alarmes criados com tags quebram o `DescribeAlarms`
  no protocolo JSON do provider AWS v6 (`KeyError: 'Tags'`). Por isso os alarmes usam um
  provider dedicado que **omite as tags padrão só quando `use_localstack = true`** (ver
  `infra/providers.tf`). Na conta real todos os recursos recebem `project`, `env` e
  `managed-by=terraform`.
- **Pull da imagem da Lambda:** a LocalStack sempre faz `docker pull` da imagem do runtime ao
  criar a função. Se `public.ecr.aws` estiver lento ou inacessível na sua rede, a função fica
  em `Pending` e o `terraform apply` não termina; aponte para outra imagem compatível com
  `-e LAMBDA_RUNTIME_IMAGE_MAPPING='{"python3.13":"<imagem>"}'` no `docker run`.
- Detalhes no [ADR 0002](docs/adr/0002-localstack-vs-conta-real.md).

## Estrutura de pastas

```text
.
├── src/netdiag_monitor/      # código da Lambda (só stdlib + boto3 do runtime)
│   ├── config.py             # validação dos alvos (TARGETS_JSON)
│   ├── checks.py             # check_dns / check_http / check_tcp / run_checks (núcleo com dublês)
│   ├── adapters.py           # I/O real: getaddrinfo com timeout, urllib sem redirect, TCP connect
│   ├── metrics.py            # build_metric_data + publish_metrics (lotes de 20)
│   ├── logs.py               # eventos JSON de uma linha
│   └── handler.py            # lambda_handler
├── tests/                    # unitários (pytest + moto) e integration/ (LocalStack)
├── infra/                    # Terraform: Lambda, IAM, EventBridge, alarmes (incl. burn rate), SNS, dashboard
│   └── tests/                # terraform test com mock_provider
├── docs/adr/                 # decisões de arquitetura
├── openspec/                 # specs vivas e changes arquivadas
├── .github/                  # CI, Dependabot, templates de issue e PR
├── CHANGELOG.md              # histórico de versões (Keep a Changelog)
└── SECURITY.md               # como reportar vulnerabilidades
```

## Especificação e decisões

- Spec viva: [`openspec/specs/network-monitor/spec.md`](openspec/specs/network-monitor/spec.md)
- Changes arquivadas (origem do projeto; TCP + burn rate): [`openspec/changes/archive/`](openspec/changes/archive/)
- Histórico de versões: [`CHANGELOG.md`](CHANGELOG.md)
- ADRs: [`docs/adr/`](docs/adr/README.md)

## Roadmap

- [x] Checagem **TCP connect** com métrica e alarme próprios (v0.2.0).
- [x] Alarme de **burn rate** multi-janela do SLO (v0.2.0).
- [ ] Segundo par de janelas de burn rate (6 h / 30 min, 6×) para alertas de ticket, não de página.
- [ ] Checagem TLS (dias até o vencimento do certificado) como métrica.
- [ ] Checagens em paralelo (threads) para listas maiores de alvos.
- [ ] Opção de **EMF** no lugar de PutMetricData para alto volume ([ADR 0004](docs/adr/0004-putmetricdata-vs-emf.md)).
- [ ] Extrair um pacote `netdiag-core` compartilhado com o netdiag-cli ([ADR 0005](docs/adr/0005-reuso-do-netdiag-cli.md)).

## Licença

[MIT](LICENSE) © 2026 Luiz Henrique de Jesus
