# Política de segurança

Este é um projeto de portfólio, mantido no tempo livre e sem SLA.

## Versões suportadas

Só a versão mais recente da branch `main` recebe correções.

## Como reportar

Não abra issue pública para vulnerabilidades. Use o
[relato privado de vulnerabilidades do GitHub](https://github.com/LuizH12380/aws-netdiag-monitor/security/advisories/new)
com a descrição, os passos para reproduzir e o impacto esperado. A ideia é responder em até
7 dias.

## Escopo

- Código da Lambda (`src/`), infraestrutura (`infra/`) e workflows (`.github/`).
- Interessam especialmente: permissões IAM além do necessário, segredos expostos, injeção via
  configuração de alvos e ações do CI com permissões excessivas.
- O projeto não mantém nenhuma infraestrutura em conta AWS real; os testes usam a LocalStack
  com credenciais falsas (`test`/`test`).
