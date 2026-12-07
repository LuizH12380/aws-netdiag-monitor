# Um único provider serve tanto para a LocalStack quanto para uma conta real (ADR 0002):
# com use_localstack = true os endpoints apontam para a LocalStack e as validações de
# credencial são puladas; com false (padrão) vale a cadeia normal de credenciais da AWS.
provider "aws" {
  region = var.aws_region

  access_key                  = var.use_localstack ? "test" : null
  secret_key                  = var.use_localstack ? "test" : null
  skip_credentials_validation = var.use_localstack
  skip_metadata_api_check     = var.use_localstack
  skip_requesting_account_id  = var.use_localstack

  dynamic "endpoints" {
    for_each = var.use_localstack ? [var.localstack_endpoint] : []
    content {
      cloudwatch = endpoints.value
      events     = endpoints.value
      iam        = endpoints.value
      lambda     = endpoints.value
      logs       = endpoints.value
      sns        = endpoints.value
      sts        = endpoints.value
    }
  }

  default_tags {
    tags = local.tags
  }
}

# Provider só para os alarmes do CloudWatch. Na LocalStack 4.9, um alarme criado com tags
# quebra o DescribeAlarms no protocolo JSON usado pelo provider AWS v6 (KeyError: 'Tags' no
# serializador da LocalStack), e o apply fica em retry. Por isso, apenas com
# use_localstack = true os alarmes são criados sem as tags padrão; numa conta real eles
# recebem as mesmas tags de todos os outros recursos.
provider "aws" {
  alias  = "alarms"
  region = var.aws_region

  access_key                  = var.use_localstack ? "test" : null
  secret_key                  = var.use_localstack ? "test" : null
  skip_credentials_validation = var.use_localstack
  skip_metadata_api_check     = var.use_localstack
  skip_requesting_account_id  = var.use_localstack

  dynamic "endpoints" {
    for_each = var.use_localstack ? [var.localstack_endpoint] : []
    content {
      cloudwatch = endpoints.value
      sts        = endpoints.value
    }
  }

  default_tags {
    tags = var.use_localstack ? {} : local.tags
  }
}
