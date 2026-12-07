# Design: checagem TCP e burn rate

## Checagem TCP

- Adaptador `tcp_connect(host, port, timeout)` com `socket.create_connection`, que já tenta
  todos os endereços do `getaddrinfo` (IPv6 e IPv4) e fecha o socket logo após o handshake.
  Nenhum byte de aplicação é enviado: a checagem prova que a porta aceita conexões, não que o
  protocolo responde (para HTTP já existe o tipo `http`).
- O timeout do `socket` vale por tentativa de conexão, não para a resolução de nome. Para
  manter o limite total, a resolução usa o `system_resolve` existente (que tem timeout) e a
  conexão é feita endereço por endereço com o tempo restante. Exceções: `TimeoutError` vira
  "timeout após Ns"; outros `OSError` (recusada, rede inalcançável) viram falha com a
  mensagem do sistema.
- `check_tcp` segue o padrão dos outros checks: recebe o adaptador por injeção e um relógio
  falso nos testes; nenhum teste unitário abre conexão fora do loopback.

## Métrica e alarme próprios

`TcpConnectTime` é publicada no lugar de `CheckLatency` para alvos `tcp`. Motivo: o tempo
de handshake é praticamente um RTT de rede, ordens de grandeza menor que uma resposta HTTP
completa; misturar os dois na mesma métrica tornaria o limiar padrão inútil para um dos
tipos. Publicar as duas dobraria o custo de métricas sem ganho (ADR 0006). O limiar padrão
do alarme TCP é 300 ms.

## Burn rate (multi-window, multi-burn-rate)

Para um SLO de disponibilidade `S` (ex.: 99%), o orçamento de erro é `1 − S`. Numa janela
`w`, com SLI = `Average(CheckSuccess)`:

```
burn_rate(w) = (1 − Average(CheckSuccess) em w) / (1 − S)
```

Burn rate 1 consome o orçamento exatamente em 30 dias; 14,4 consome 2% do orçamento mensal em
1 hora (14,4 × 1 h / 720 h). Seguindo o *SRE Workbook* (Google), a página rápida exige as
duas janelas acima do limiar: a longa (1 h) garante que o consumo é relevante e a curta
(5 min) garante que ainda está acontecendo, para o alarme voltar a OK rápido depois da
correção.

No CloudWatch todas as métricas de um alarme compartilham o mesmo período de avaliação, então
cada janela é um alarme de *metric math* separado (`period` = janela, 1 período avaliado,
expressão `(1 - success) * 100 / (100 - S%)`) e um **alarme composto**
`ALARM(longo) AND ALARM(curto)` é o único que notifica o SNS. Dado ausente é `notBreaching`
nas duas janelas (o monitor parado já é coberto pelo alarme de falha, que trata ausência
como falha).

Validações no Terraform: janela curta menor que a longa e não menor que o intervalo de
checagem; `limiar × (1 − S) ≤ 1` (senão o alarme seria inalcançável).

## LocalStack

A LocalStack 4.9 aceita `PutMetricAlarm` com `Metrics` (metric math) e `PutCompositeAlarm`;
o teste de integração confere a criação e a regra do composto, não a avaliação do metric math
(que não é documentada como emulada). Os alarmes compostos usam o mesmo provider sem tags na
LocalStack que os alarmes de métrica (ADR 0002).
