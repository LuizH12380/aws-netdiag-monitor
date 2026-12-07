# Tarefas

## 1. Núcleo (TDD)
- [ ] 1.1 Testes e implementação de `config.load_targets` (validação de tipos, nomes únicos, padrões)
- [ ] 1.2 Testes e implementação de `check_dns` e `check_http` com dublês (sucesso, falha, timeout, status inesperado)
- [ ] 1.3 Testes e implementação de `run_checks` (falha de um alvo não interrompe os demais)

## 2. Observabilidade (TDD)
- [ ] 2.1 Testes e implementação de `build_metric_data` e `publish_metrics` (lotes; moto)
- [ ] 2.2 Testes e implementação dos logs JSON (um por checagem + resumo)
- [ ] 2.3 Testes e implementação de `lambda_handler` com dependências injetadas

## 3. Infraestrutura
- [ ] 3.1 Terraform: Lambda, IAM mínimo, grupo de logs, regra agendada, SNS
- [ ] 3.2 Terraform: alarmes por alvo, alarme de erro da Lambda e dashboard
- [ ] 3.3 `terraform test` com `mock_provider` cobrindo alarmes, IAM e agendamento
- [ ] 3.4 Provider configurável (`use_localstack`)

## 4. Integração e entrega
- [ ] 4.1 Teste de integração na LocalStack (apply, invocar, métricas, alarmes, dashboard, destroy)
- [ ] 4.2 CI: job de unitários + lint + terraform test + openspec; job de integração com LocalStack
- [ ] 4.3 README com diagrama mermaid, SLO de exemplo e seção "Publicar numa conta real"
