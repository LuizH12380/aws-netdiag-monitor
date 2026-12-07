## O que muda

<!-- Resumo curto e link para a change em openspec/changes/ quando houver. -->

## Como foi testado

- [ ] `uv run pytest` e `uv run ruff check . && uv run ruff format --check .`
- [ ] `terraform -chdir=infra test`
- [ ] `openspec validate --all --strict`
- [ ] Integração na LocalStack (`uv run pytest -m integration`), se mexeu em infra ou na Lambda

## Checklist

- [ ] Testes escritos antes do código (TDD)
- [ ] README/ADR atualizados se a decisão for relevante
- [ ] Sem segredos, credenciais ou dados reais de terceiros
