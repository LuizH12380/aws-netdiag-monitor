# aws-netdiag-monitor

[![CI](https://github.com/LuizH12380/aws-netdiag-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/LuizH12380/aws-netdiag-monitor/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.13-blue)
![Terraform](https://img.shields.io/badge/terraform-1.17-7B42BC)
![LocalStack](https://img.shields.io/badge/localstack-4.9-2BBBAD)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

Monitor de rede **serverless** com observabilidade no **CloudWatch**. Uma regra agendada do
**EventBridge** dispara, a cada 5 minutos, uma **Lambda Python** que checa uma lista
configurável de alvos (**DNS** e **HTTP**), publica **métricas customizadas** por alvo
(sucesso/falha e latência), escreve **logs JSON estruturados** e alimenta **alarmes** (falha
consecutiva, latência alta, erro do próprio monitor) que notificam um tópico **SNS**, além de
um **dashboard** — tudo em **Terraform**.

Roda inteiro na **LocalStack** (sem conta AWS) e está pronto para uma conta real.

## Por que existe

Projeto de portfólio para exercitar **observabilidade** e **pensamento sistêmico**:

- **Métricas, logs e alarmes como produto.** Cada checagem vira um ponto `CheckSuccess`
  (1/0) e `CheckLatency` (ms) com dimensão `Target`; cada execução gera um log JSON por alvo
  e um resumo. Os alarmes pensam no sistema, não só no alvo: **ausência de dados também é
  falha** (se o monitor parar, o alarme dispara) e o monitor tem seu próprio alarme de erro.
- **SLO simples e orçamento de erro** documentados e visíveis no dashboard (ver abaixo).
- **Requisitos primeiro (OpenSpec) e TDD.** A funcionalidade nasceu como uma change em
  [`openspec/`](openspec/) e cada cenário virou teste antes do código (no histórico, `test:`
  vem antes de `feat:`). Os testes unitários **nunca acessam a rede externa**.
- **Infra testável sem nuvem.** `terraform test` com `mock_provider` verifica alarmes, IAM,
  agendamento e dashboard; a integração aplica tudo de verdade na LocalStack.
- **Decisões registradas** em [ADRs](docs/adr/README.md): sem ICMP na Lambda, PutMetricData
  vs EMF, LocalStack vs conta real, reuso do [netdiag-cli](https://github.com/LuizH12380/netdiag-cli).

## Arquitetura

```mermaid
flowchart LR
    EB["EventBridge<br/>rate(5 minutes)"] -->|invoca| L["Lambda netdiag-monitor<br/>Python 3.13"]
    L -->|DNS getaddrinfo| D[(alvos DNS)]
    L -->|HTTP GET| H[(alvos HTTP)]
    L -->|PutMetricData<br/>NetDiagMonitor| M["CloudWatch Metrics<br/>CheckSuccess / CheckLatency / FailedTargets"]
    L -->|stdout JSON| LG["CloudWatch Logs<br/>/aws/lambda/netdiag-monitor-dev"]
    M --> A1["Alarme: falha consecutiva<br/>(por alvo)"]
    M --> A2["Alarme: latência alta<br/>(por alvo)"]
    LM["AWS/Lambda Errors"] --> A3["Alarme: erro do monitor"]
    A1 & A2 & A3 -->|ALARM / OK| SNS["SNS netdiag-monitor-dev-alerts"]
    SNS -.->|opcional| E["e-mail"]
    M --> DB["Dashboard CloudWatch<br/>(SLI, latência, alarmes)"]
    LM --> DB
```

### Métricas e alarmes

| Métrica (namespace `NetDiagMonitor`) | Unidade | Dimensão | Quando |
|---|---|---|---|
| `CheckSuccess` | 1 ou 0 | `Target` | toda checagem |
| `CheckLatency` | ms | `Target` | só em sucesso |
| `FailedTargets` | Count | — | uma vez por execução |

| Alarme | Regra | Dado ausente |
|---|---|---|
| `<prefixo>-<alvo>-failing` | `Minimum(CheckSuccess) < 1` em 3 de 3 períodos de 5 min | **breaching** (monitor parado = falha) |
| `<prefixo>-<alvo>-latency-high` | `Average(CheckLatency) > limiar` (padrão 1000 ms, por alvo) em 2 de 3 | notBreaching |
| `<prefixo>-lambda-errors` | `Sum(AWS/Lambda Errors) >= 1` em 1 período | notBreaching |

Todos notificam o tópico SNS em `ALARM` e em `OK`.

## SLO de exemplo

| Item | Definição |
|---|---|
| **SLI** | fração de checagens bem-sucedidas de um alvo = `Average(CheckSuccess)` |
| **SLO** | **99%** por alvo em janela móvel de **30 dias** (`slo_target_percent`) |
| **Volume** | 1 checagem a cada 5 min → 8.640 checagens/mês por alvo |
| **Orçamento de erro** | 1% = **~86 checagens com falha/mês** (~7 h de indisponibilidade) |
| **Política** | o alarme de falha consecutiva (15 min) consome ~3 checagens do orçamento antes de avisar; se o orçamento do mês acabar, mudanças no alvo param até a causa ser tratada |

O dashboard mostra o SLI do período selecionado (widget *single value*, use 30 dias). Um
alarme de **burn rate** (consumo rápido do orçamento) está no roadmap.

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

A integração usa só alvos locais (`localhost` e o endereço não roteável `192.0.2.1`), então
também não depende da internet. Os testes AWS usam **boto3** (não é preciso AWS CLI/awslocal).

## Uso (na LocalStack)

```bash
docker run -d --name localstack -p 127.0.0.1:4566:4566 \
  -v /var/run/docker.sock:/var/run/docker.sock localstack/localstack:4.9

cd infra
terraform init
terraform apply -var use_localstack=true \
  -var 'targets=[{"name":"local-dns","type":"dns","host":"localhost"},
                 {"name":"blackhole-http","type":"http","url":"http://192.0.2.1/","timeout":1}]'
```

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

Saída real (resumida) e os logs JSON correspondentes no CloudWatch Logs:

```json
{"level": "WARNING", "event": "summary", "total": 2, "failed": 1,
 "failed_targets": ["blackhole-http"], "duration_ms": 1005.4,
 "results": [
   {"target": "local-dns", "type": "dns", "ok": true, "latency_ms": 3.605, "error": null,
    "addresses": ["::1", "127.0.0.1"]},
   {"target": "blackhole-http", "type": "http", "ok": false, "latency_ms": null,
    "error": "timeout após 1s"}]}
```

```text
{"level":"INFO","event":"check","target":"local-dns","type":"dns","ok":true,"latency_ms":3.605,"error":null,"addresses":["::1","127.0.0.1"]}
{"level":"WARNING","event":"check","target":"blackhole-http","type":"http","ok":false,"latency_ms":null,"error":"timeout após 1s"}
{"level":"WARNING","event":"summary","total":2,"failed":1,"failed_targets":["blackhole-http"],"duration_ms":1005.4}
```

Na sequência, a própria LocalStack levou o alarme `netdiag-monitor-dev-blackhole-http-failing`
para `ALARM` e manteve os demais em `OK`. Para remover: `terraform destroy -var use_localstack=true ...`.

### Configuração dos alvos

```hcl
targets = [
  { name = "example-com-dns",  type = "dns",  host = "example.com" },
  { name = "example-com-http", type = "http", url = "https://example.com/", expected_status = 200,
    timeout = 3, latency_threshold_ms = 800 },
]
```

- `dns`: sucesso se `getaddrinfo` devolver ao menos um endereço; latência = tempo de resolução.
- `http`: `GET` sem seguir redirecionamentos; sucesso se o status for `expected_status` (ou
  < 400 quando omitido); latência = tempo até a resposta.
- **ICMP não é suportado**: a Lambda não permite sockets raw ([ADR 0003](docs/adr/0003-sem-icmp-na-lambda.md)).

Outras variáveis: `check_interval_minutes` (5), `failure_evaluation_periods` (3),
`default_latency_threshold_ms` (1000), `alarm_email`, `schedule_enabled`, `log_retention_days`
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
| CloudWatch alarmes | 5 alarmes padrão | 10 alarmes | US$ 0 |
| CloudWatch dashboard | 1 | 3 dashboards | US$ 0 |
| PutMetricData | 8.640 chamadas | 1 M requisições de API | US$ 0 |
| CloudWatch Logs | < 50 MB | 5 GB | US$ 0 |
| SNS (e-mail) | poucas notificações | 1.000 e-mails | US$ 0 |

Fora do nível gratuito, cada alvo extra custa ~US$ 0,60/mês (2 métricas a US$ 0,30) + US$ 0,20
(2 alarmes a US$ 0,10). Confira sempre a página de preços atual.

## Diferenças entre LocalStack e AWS

- Tudo que este projeto usa (Lambda, EventBridge, CloudWatch métricas/alarmes/dashboard,
  Logs, SNS, IAM) funciona na LocalStack 4.9 gratuita, então **não há recurso validado só com
  `mock_provider`**; o `terraform test` existe para testar o plano rapidamente, sem Docker.
- A LocalStack não envia e-mail do SNS e não aplica políticas IAM por padrão.
- **Contorno de bug:** na LocalStack 4.9, alarmes criados com tags quebram o `DescribeAlarms`
  no protocolo JSON do provider AWS v6 (`KeyError: 'Tags'`). Por isso os alarmes usam um
  provider dedicado que **omite as tags padrão só quando `use_localstack = true`** (ver
  `infra/providers.tf`). Na conta real todos os recursos recebem `project`, `env` e
  `managed-by=terraform`.
- Detalhes no [ADR 0002](docs/adr/0002-localstack-vs-conta-real.md).

## Estrutura de pastas

```text
.
├── src/netdiag_monitor/      # código da Lambda (só stdlib + boto3 do runtime)
│   ├── config.py             # validação dos alvos (TARGETS_JSON)
│   ├── checks.py             # check_dns / check_http / run_checks (núcleo com dublês)
│   ├── adapters.py           # I/O real: getaddrinfo com timeout, urllib sem redirect
│   ├── metrics.py            # build_metric_data + publish_metrics (lotes de 20)
│   ├── logs.py               # eventos JSON de uma linha
│   └── handler.py            # lambda_handler
├── tests/                    # unitários (pytest + moto) e integration/ (LocalStack)
├── infra/                    # Terraform: Lambda, IAM, EventBridge, alarmes, SNS, dashboard
│   └── tests/                # terraform test com mock_provider
├── docs/adr/                 # decisões de arquitetura
├── openspec/                 # specs vivas e changes arquivadas
└── .github/workflows/ci.yml  # unit + lint + terraform test + openspec; integração LocalStack
```

## Especificação e decisões

- Spec viva: [`openspec/specs/network-monitor/spec.md`](openspec/specs/network-monitor/spec.md)
- Change que originou o projeto: [`openspec/changes/archive/`](openspec/changes/archive/)
- ADRs: [`docs/adr/`](docs/adr/README.md)

## Roadmap

- Checagem **TCP connect** (porta arbitrária), como o fallback do netdiag-cli.
- Alarme de **burn rate** do SLO (janelas de 1 h e 6 h) com metric math.
- Checagens em paralelo (threads) para listas maiores de alvos.
- Opção de **EMF** no lugar de PutMetricData para alto volume ([ADR 0004](docs/adr/0004-putmetricdata-vs-emf.md)).
- Extrair um pacote `netdiag-core` compartilhado com o netdiag-cli ([ADR 0005](docs/adr/0005-reuso-do-netdiag-cli.md)).

## Licença

[MIT](LICENSE) © 2026 Luiz Henrique de Jesus
