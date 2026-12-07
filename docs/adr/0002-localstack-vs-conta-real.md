# ADR 0002 — LocalStack para desenvolvimento e CI; conta real como opção

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

Não existe conta AWS para este projeto, e foi decidido que **nenhuma** deve ser criada para
ele. Mesmo assim, a infraestrutura precisa ser exercitada de verdade (apply, invocação da
Lambda, leitura das métricas) e ficar pronta para ser publicada numa conta real no futuro.

## Decisão

- Todo `terraform apply` local e de CI roda contra a **LocalStack fixada em
  `localstack/localstack:4.9`** (a tag `latest` passou a exigir token pago), com credenciais
  falsas `test/test` em `us-east-1`.
- O provider AWS é configurável pela variável **`use_localstack`** (padrão `false`): quando
  `true`, todos os endpoints usados apontam para `localstack_endpoint` e as validações de
  credencial/conta são puladas. Com `false`, o mesmo código vale para uma conta real.
- A LocalStack precisa do socket do Docker (`/var/run/docker.sock`) para executar a Lambda
  num container `public.ecr.aws/lambda/python:3.13`.
- No CI, a LocalStack sobe como **service container** do GitHub Actions num job separado
  (`integration`), que só roda depois do job de unitários.
- O comportamento do plano (alarmes, IAM, dashboard) também é verificado sem nenhuma nuvem
  com `terraform test` + `mock_provider`.

## Alternativas consideradas

- **Conta real com orçamento baixo:** mais fiel, mas exige cartão, credenciais no CI (OIDC) e
  disciplina de `destroy`; descartado por decisão do dono do projeto.
- **Só `terraform validate`/`plan`:** não prova que a Lambda executa nem que as métricas chegam.
- **LocalStack `latest` / Pro:** requer token pago.

## Consequências

- O ciclo completo (apply → invoke → métricas → alarmes → destroy) roda em ~1–2 min sem custo.
- A LocalStack avalia alarmes simples do CloudWatch, mas não envia e-mails do SNS nem aplica
  políticas IAM por padrão; os testes de integração verificam que os alarmes **existem e estão
  bem configurados**, não a entrega real da notificação nem o efeito do IAM.
- Bug contornado: na 4.9, alarmes criados com tags quebram o `DescribeAlarms` no protocolo JSON
  do provider AWS v6 (`KeyError: 'Tags'`). Os alarmes usam um provider dedicado que omite as
  tags padrão **apenas** com `use_localstack = true`.
- Diferenças de comportamento entre LocalStack e AWS são possíveis; a seção "Publicar numa
  conta real" do README lista o roteiro para validar na AWS se um dia houver conta.
