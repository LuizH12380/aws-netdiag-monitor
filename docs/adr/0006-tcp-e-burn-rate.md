# ADR 0006 — Checagem TCP com métrica própria e burn rate multi-janela com alarme composto

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

Dois itens do roadmap entraram juntos na change `add-tcp-check-and-slo-burn-rate`:

1. **Alvos TCP** (`host` + `port`): sem ICMP na Lambda (ADR 0003), abrir uma conexão é o jeito
   portátil de saber se serviços que não falam HTTP (banco, SMTP, SSH, brokers) aceitam
   conexões. A dúvida era **onde publicar a latência**: na mesma `CheckLatency` dos alvos
   DNS/HTTP ou numa métrica nova.
2. **Burn rate do SLO**: o alarme de falha consecutiva (3 × 5 min) só percebe quedas
   contínuas; um alvo que falha de forma intercalada consome o orçamento de erro sem disparar
   nada. O padrão de mercado (Google *SRE Workbook*, cap. 5) é o alarme **multi-janela,
   multi-burn-rate**. No CloudWatch, todas as métricas de um alarme compartilham o mesmo
   período, então duas janelas não cabem num alarme só.

## Decisão

**TCP.** Alvos `tcp` publicam `CheckSuccess` (o SLI é o mesmo para todos os tipos) e, em
sucesso, **`TcpConnectTime`** no lugar de `CheckLatency`, com alarme próprio
`<prefixo>-<alvo>-tcp-connect-slow` (limiar padrão 300 ms, `connect_threshold_ms` por alvo).
O handshake é quase um RTT e fica uma ordem de grandeza abaixo de uma resposta HTTP; misturar
os dois numa métrica faria o limiar padrão de 1000 ms nunca disparar para TCP. O timeout é
**total** (resolução + tentativas em cada endereço com o tempo restante), igual ao contrato
dos outros tipos. Nenhum dado de aplicação é enviado.

**Burn rate.** Para cada alvo, dois alarmes de *metric math* com
`burn = (1 - success) * 100 / (100 - SLO%)` sobre `Average(CheckSuccess)` (janela longa de
60 min e curta de 5 min, limiar 14,4) e um **alarme composto**
`ALARM(longo) AND ALARM(curto)`, que é o único que notifica o SNS. Dado ausente é
`notBreaching` (monitor parado já é coberto pelo alarme de falha, que trata ausência como
falha). Tudo configurável e desligável (`burn_rate_alarm_enabled`).

## Alternativas consideradas

- **Publicar `CheckLatency` e `TcpConnectTime` para TCP:** dobra as métricas customizadas do
  alvo (US$ 0,30 cada fora do nível gratuito) sem informação nova.
- **Limiar por tipo no mesmo `CheckLatency`:** funciona no alarme, mas o widget e as consultas
  continuariam misturando grandezas diferentes.
- **Burn rate só com janela longa:** demora para voltar a OK depois da correção e dispara
  por consumo que já parou.
- **Limiar equivalente sem metric math** (`Average(CheckSuccess) <= 1 - 14,4 × 1%`): mais
  barato de ler, mas esconde a fórmula; o metric math deixa o burn rate visível no console e
  no dashboard.
- **Janela lenta adicional (6 h / 30 min, 6×) para ticket:** útil, mas dobraria de novo o
  número de alarmes; fica no roadmap.

## Consequências

- Por alvo: +2 alarmes padrão (1 métrica cada) e +1 alarme composto. Numa conta real o
  composto custa US$ 0,50/mês e não entra no nível gratuito de 10 alarmes (ver README).
- A LocalStack 4.9 cria os alarmes de metric math e compostos, mas registra que não avalia
  esse tipo de configuração: o teste de integração prova a criação e a regra, não o disparo.
  A expressão e os períodos são cobertos também pelo `terraform test`.
- Alarmes compostos usam o provider `aws.alarms` (sem tags na LocalStack, ADR 0002).
