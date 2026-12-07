# ADR 0004 — Métricas via PutMetricData (e não Embedded Metric Format)

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

As checagens geram, por alvo, uma métrica de sucesso (1/0) e uma de latência (ms). Há duas
formas de publicar métricas customizadas a partir de uma Lambda:

1. **`PutMetricData`** (chamada de API síncrona do CloudWatch);
2. **Embedded Metric Format (EMF)**: escrever um JSON com bloco `_aws` no log; o CloudWatch
   Logs extrai as métricas de forma assíncrona.

## Decisão

Usar **`PutMetricData`**, em lote (até 20 pontos por chamada), com namespace `NetDiagMonitor`
e dimensão `Target`. Os logs continuam JSON estruturado (um evento por checagem + um resumo),
mas sem o bloco `_aws` do EMF.

Motivos:

- **Testabilidade:** a LocalStack 4.9 gratuita implementa `PutMetricData`/`GetMetricStatistics`,
  enquanto a extração de métricas a partir de logs EMF não é algo que ela documente emular;
  com EMF o teste de integração não conseguiria provar de forma confiável que as métricas
  chegaram.
- **Falha explícita:** erro ao publicar vira exceção na Lambda (métrica `Errors` da própria
  Lambda e alarme), em vez de uma linha de log silenciosamente mal formatada.
- **Custo irrelevante nesta escala:** 1 chamada a cada 5 min ≈ 8.640 chamadas/mês, dentro do
  1 milhão de requisições de API do nível gratuito do CloudWatch.

## Alternativas consideradas

- **EMF:** zero chamadas de API, sem latência extra na Lambda e ótimo para alto volume; seria
  a escolha numa conta real com muitos alvos ou execuções por minuto. O módulo de métricas
  isola a montagem dos pontos (`build_metric_data`), então trocar por EMF é local.
- **Lambda Powertools (Metrics):** usa EMF e adicionaria dependência ao zip.

## Consequências

- A Lambda precisa de `cloudwatch:PutMetricData` no IAM; como a ação não aceita restrição por
  recurso, a política usa `Resource: "*"` **com condição** `cloudwatch:namespace = NetDiagMonitor`.
- Cada execução faz uma chamada de rede a mais (dezenas de ms).
