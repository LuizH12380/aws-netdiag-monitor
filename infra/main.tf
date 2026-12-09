locals {
  prefix    = "${var.project_name}-${var.env}"
  namespace = "NetDiagMonitor"
  period    = var.check_interval_minutes * 60

  tags = {
    project      = var.project_name
    env          = var.env
    "managed-by" = "terraform"
  }

  targets_by_name = { for t in var.targets : t.name => t }
  tcp_targets     = { for k, t in local.targets_by_name : k => t if t.type == "tcp" }
  non_tcp_targets = { for k, t in local.targets_by_name : k => t if t.type != "tcp" }
  tls_targets     = { for k, t in local.targets_by_name : k => t if t.type == "tls" }
  burn_targets    = var.burn_rate_alarm_enabled ? local.targets_by_name : {}
  slow_targets    = var.slow_burn_alarm_enabled ? local.targets_by_name : {}

  # Atributos que só o Terraform usa (alarmes) e não vão para a Lambda.
  terraform_only_attrs = ["latency_threshold_ms", "connect_threshold_ms", "cert_expiry_threshold_days"]

  # Remove atributos nulos: a Lambda aplica os próprios padrões.
  targets_json = jsonencode([
    for t in var.targets : {
      for k, v in t : k => v if v != null && !contains(local.terraform_only_attrs, k)
    }
  ])
}

# ---------------------------------------------------------------- pacote da Lambda

data "archive_file" "lambda" {
  type        = "zip"
  source_dir  = "${path.module}/../src"
  output_path = "${path.module}/build/lambda.zip"
  excludes    = ["**/__pycache__/**", "**/*.pyc"]
}

# ---------------------------------------------------------------- logs

resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${local.prefix}"
  retention_in_days = var.log_retention_days
}

# ---------------------------------------------------------------- IAM (menor privilégio)

resource "aws_iam_role" "lambda" {
  name = "${local.prefix}-lambda"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "lambda" {
  name = "${local.prefix}-lambda"
  role = aws_iam_role.lambda.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteOwnLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.lambda.arn}:*"
      },
      {
        # PutMetricData não aceita restrição por recurso; a condição limita ao namespace.
        Sid      = "PutOwnMetrics"
        Effect   = "Allow"
        Action   = "cloudwatch:PutMetricData"
        Resource = "*"
        Condition = {
          StringEquals = { "cloudwatch:namespace" = local.namespace }
        }
      },
    ]
  })
}

# ---------------------------------------------------------------- Lambda

resource "aws_lambda_function" "monitor" {
  function_name    = local.prefix
  description      = "Checa alvos DNS/HTTP/TCP/TLS e publica métricas no CloudWatch"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.13"
  handler          = "netdiag_monitor.handler.lambda_handler"
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256
  memory_size      = 128
  timeout          = var.lambda_timeout_seconds

  environment {
    variables = {
      TARGETS_JSON     = local.targets_json
      METRIC_NAMESPACE = local.namespace
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda, aws_iam_role_policy.lambda]
}

# ---------------------------------------------------------------- agendamento

resource "aws_cloudwatch_event_rule" "schedule" {
  name                = "${local.prefix}-schedule"
  description         = "Dispara o monitor de rede"
  schedule_expression = "rate(${var.check_interval_minutes} ${var.check_interval_minutes == 1 ? "minute" : "minutes"})"
  state               = var.schedule_enabled ? "ENABLED" : "DISABLED"
}

resource "aws_cloudwatch_event_target" "lambda" {
  rule = aws_cloudwatch_event_rule.schedule.name
  arn  = aws_lambda_function.monitor.arn
}

resource "aws_lambda_permission" "events" {
  statement_id  = "AllowEventBridgeInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.monitor.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.schedule.arn
}

# ---------------------------------------------------------------- notificação

# Sem KMS gerenciada pela AWS (alias/aws/sns): alarmes do CloudWatch não conseguem publicar
# em tópicos cifrados com essa chave. Para cifrar, use uma CMK com política para o CloudWatch.
resource "aws_sns_topic" "alerts" {
  name = "${local.prefix}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alarm_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

# Alertas de ticket (não acordam ninguém): burn rate lento e vencimento de certificado.
resource "aws_sns_topic" "tickets" {
  name = "${local.prefix}-tickets"
}

resource "aws_sns_topic_subscription" "ticket_email" {
  count     = var.ticket_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.tickets.arn
  protocol  = "email"
  endpoint  = var.ticket_email
}
