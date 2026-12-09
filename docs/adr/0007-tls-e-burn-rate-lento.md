# ADR 0007 — Checagem TLS com métrica de dias e burn rate lento num tópico de tickets

- **Status:** Aceito
- **Data:** 2026-12-09

## Contexto

Dois itens do roadmap entraram juntos na change `add-tls-expiry-and-slow-burn`:

1. **Vencimento de certificado.** O alvo `http` com `https://` só falha depois que o
   certificado vence. As perguntas eram: o que conta como falha numa checagem TLS e por onde
   chega o aviso antecipado.
2. **Segundo par de burn rate.** O par rápido (1 h / 5 min, 14,4×) da ADR 0006 pega
   incêndios. Um consumo lento e constante (ex.: 10% de falhas por um dia) fica abaixo de
   14,4 e só aparece quando o orçamento já acabou. O *SRE Workbook* (cap. 5) recomenda
   6 h / 30 min com limiar 6, encaminhado como **ticket** e não como página.

## Decisão

**TLS.** Novo tipo `tls` (`host`, `port` padrão 443): conexão TCP com timeout total +
handshake com `ssl.create_default_context()` (cadeia e nome verificados, SNI = `host`).
Certificado inválido, vencido, autoassinado ou com nome errado **é falha** (`CheckSuccess`=0),
porque quebra os clientes reais. Em sucesso, publica `CheckLatency` (conexão + handshake) e
**`TlsCertDaysToExpiry`** (dias com fração). Alarme `<prefixo>-<alvo>-cert-expiring`:
`Minimum(TlsCertDaysToExpiry) < 14` (por alvo com `cert_expiry_threshold_days`), 1 período,
dado ausente `notBreaching`.

**Burn rate lento.** Mesmo desenho da ADR 0006 (dois alarmes de metric math + composto AND)
com janelas de 360 e 30 min e limiar 6, em recursos separados para não alterar nomes nem
endereços do par rápido. Validações impedem que os nomes `burn-rate-<N>m` colidam.

**Página × ticket.** Novo tópico SNS `<prefixo>-tickets` recebe `slo-slow-burn` e
`cert-expiring`; o tópico `alerts` continua com o que exige ação imediata.

## Alternativas consideradas

- **Ler o certificado sem verificar (`CERT_NONE`) para sempre ter os dias:** daria a métrica
  até para certificado autoassinado, mas faria um alvo quebrado para os clientes parecer
  saudável. Quem precisa monitorar certificado interno pode, no futuro, configurar uma CA.
- **Dias até o vencimento como campo do alvo `http`:** misturaria duas perguntas na mesma
  checagem e não cobre serviços TLS que não são HTTP (SMTPS, LDAPS, bancos).
- **Um único tópico com severidade no texto:** obriga quem assina a filtrar mensagens; dois
  tópicos permitem rotear página e ticket para destinos diferentes só com assinaturas.
- **Generalizar os pares de burn rate num `for_each` por (alvo, par):** menos código, mas
  mudaria os endereços dos alarmes já existentes (recriação na atualização).

## Consequências

- Por alvo: +2 alarmes padrão e +1 composto (par lento, desligável com
  `slow_burn_alarm_enabled`). Por alvo `tls`: +1 métrica e +1 alarme. +1 tópico SNS.
- A janela de 6 h fica dentro do limite do CloudWatch (período × avaliações ≤ 1 dia); a
  validação limita a janela longa lenta a 1440 min.
- Testes do adaptador usam uma CA de teste (`trustme`, só em desenvolvimento) e servidor TLS
  em loopback; nada sai da máquina. Na LocalStack, o alvo `tls` usa o certificado que ela
  mesma serve.
