# Tarefas

## 1. Checagem TLS (TDD)
- [x] 1.1 Testes e implementação da validação de alvos `tls` em `config.load_targets` (`host`, `port` padrão 443)
- [x] 1.2 Testes e implementação do adaptador `tls_handshake` (loopback com CA de teste: sucesso, certificado não confiável, porta fechada)
- [x] 1.3 Testes e implementação de `check_tls` (dias até o vencimento) e do despacho em `run_checks`/`handler`
- [x] 1.4 Testes e implementação da métrica `TlsCertDaysToExpiry` em `build_metric_data`

## 2. Infraestrutura (TDD com `terraform test`)
- [x] 2.1 Testes do plano: alvo `tls`, alarme `cert-expiring` no tópico de tickets
- [x] 2.2 Testes do plano: burn rate lento (janelas 360/30 min, limiar 6, composto no tópico de tickets) e validações
- [x] 2.3 Implementação em `variables.tf`, `main.tf`, `alarms.tf`, `dashboard.tf` e `outputs.tf`

## 3. Integração e documentação
- [x] 3.1 Integração na LocalStack com alvos `tls` e verificação dos alarmes novos e do tópico de tickets
- [x] 3.2 ADR 0007, README (exemplo `tls`, burn rate lento, custo), CHANGELOG 0.3.0
