# Tarefas

## 1. Checagem TCP (TDD)
- [ ] 1.1 Testes e implementação da validação de alvos `tcp` em `config.load_targets` (`host`, `port` 1-65535)
- [ ] 1.2 Testes e implementação do adaptador `tcp_connect` (loopback: porta aberta, porta fechada, timeout total)
- [ ] 1.3 Testes e implementação de `check_tcp` e do despacho em `run_checks`
- [ ] 1.4 Testes e implementação da métrica `TcpConnectTime` em `build_metric_data`

## 2. Infraestrutura (TDD com `terraform test`)
- [ ] 2.1 Testes do plano: variável `targets` aceita `tcp`, alarme `tcp-connect-slow`, latência só para dns/http
- [ ] 2.2 Testes do plano: alarmes de burn rate (janelas, expressão, composto com ações) e validações
- [ ] 2.3 Implementação em `variables.tf`, `alarms.tf`, `dashboard.tf` e `outputs.tf`

## 3. Integração e documentação
- [ ] 3.1 Integração na LocalStack com alvo `tcp` e verificação dos alarmes novos
- [ ] 3.2 ADR 0006 e README (fórmula do burn rate, exemplo de alvo `tcp`, custo)
