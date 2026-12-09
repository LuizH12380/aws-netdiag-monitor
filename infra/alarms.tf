# Falha consecutiva: Minimum(CheckSuccess) < 1 em N de N períodos. Ausência de dado também é
# falha (breaching): se a Lambda parar de rodar, o alarme dispara.
resource "aws_cloudwatch_metric_alarm" "target_failing" {
  provider = aws.alarms
  for_each = local.targets_by_name

  alarm_name          = "${local.prefix}-${each.key}-failing"
  alarm_description   = "O alvo ${each.key} (${each.value.type}) falhou em ${var.failure_evaluation_periods} checagens consecutivas."
  namespace           = local.namespace
  metric_name         = "CheckSuccess"
  dimensions          = { Target = each.key }
  statistic           = "Minimum"
  period              = local.period
  evaluation_periods  = var.failure_evaluation_periods
  datapoints_to_alarm = var.failure_evaluation_periods
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# Latência alta (dns/http): Average(CheckLatency) acima do limiar em 2 de 3 períodos. Dado
# ausente não conta (falha já é coberta pelo alarme acima).
resource "aws_cloudwatch_metric_alarm" "target_latency" {
  provider = aws.alarms
  for_each = local.non_tcp_targets

  alarm_name          = "${local.prefix}-${each.key}-latency-high"
  alarm_description   = "Latência média do alvo ${each.key} acima de ${coalesce(each.value.latency_threshold_ms, var.default_latency_threshold_ms)} ms."
  namespace           = local.namespace
  metric_name         = "CheckLatency"
  dimensions          = { Target = each.key }
  statistic           = "Average"
  period              = local.period
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = coalesce(each.value.latency_threshold_ms, var.default_latency_threshold_ms)
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# Conexão TCP lenta: métrica própria (TcpConnectTime), porque o handshake é quase um RTT e
# merece um limiar bem menor que uma resposta HTTP (ADR 0006).
resource "aws_cloudwatch_metric_alarm" "target_tcp_connect" {
  provider = aws.alarms
  for_each = local.tcp_targets

  alarm_name          = "${local.prefix}-${each.key}-tcp-connect-slow"
  alarm_description   = "Tempo médio de conexão TCP com ${each.value.host}:${each.value.port} (${each.key}) acima de ${coalesce(each.value.connect_threshold_ms, var.default_tcp_connect_threshold_ms)} ms."
  namespace           = local.namespace
  metric_name         = "TcpConnectTime"
  dimensions          = { Target = each.key }
  statistic           = "Average"
  period              = local.period
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = coalesce(each.value.connect_threshold_ms, var.default_tcp_connect_threshold_ms)
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# Certificado TLS perto de vencer: alerta de ticket (dias de antecedência). O valor só muda
# quando o certificado é trocado, então 1 período basta. Certificado já vencido ou inválido
# falha o handshake e é coberto por target_failing; por isso dado ausente não dispara.
resource "aws_cloudwatch_metric_alarm" "target_cert_expiry" {
  provider = aws.alarms
  for_each = local.tls_targets

  alarm_name          = "${local.prefix}-${each.key}-cert-expiring"
  alarm_description   = "O certificado TLS de ${each.value.host}:${coalesce(each.value.port, 443)} (${each.key}) vence em menos de ${coalesce(each.value.cert_expiry_threshold_days, var.default_cert_expiry_threshold_days)} dias."
  namespace           = local.namespace
  metric_name         = "TlsCertDaysToExpiry"
  dimensions          = { Target = each.key }
  statistic           = "Minimum"
  period              = local.period
  evaluation_periods  = 1
  threshold           = coalesce(each.value.cert_expiry_threshold_days, var.default_cert_expiry_threshold_days)
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.tickets.arn]
  ok_actions          = [aws_sns_topic.tickets.arn]
}

# O próprio monitor quebrado (config inválida, falta de permissão para PutMetricData...).
resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  provider = aws.alarms

  alarm_name          = "${local.prefix}-lambda-errors"
  alarm_description   = "A Lambda do monitor terminou com erro."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.monitor.function_name }
  statistic           = "Sum"
  period              = local.period
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# ------------------------------------------------------------------ burn rate do SLO
#
# burn_rate(janela) = (1 - Average(CheckSuccess) na janela) / (1 - SLO)
#
# Multi-janela (SRE Workbook): o composto só dispara se a janela longa (consumo relevante) E a
# curta (ainda acontecendo) estiverem acima do limiar. No CloudWatch todas as métricas de um
# alarme usam o mesmo período, então cada janela é um alarme de metric math e só o composto
# notifica. Dado ausente = notBreaching (monitor parado é coberto por target_failing).

locals {
  burn_windows = {
    long  = var.burn_rate_long_window_minutes
    short = var.burn_rate_short_window_minutes
  }
  # Em porcentagem para evitar ruído de ponto flutuante na expressão (ex.: 0.010000000000000009).
  burn_rate_expression = "(1 - success) * 100 / (100 - ${var.slo_target_percent})"
}

resource "aws_cloudwatch_metric_alarm" "slo_burn_long" {
  provider = aws.alarms
  for_each = local.burn_targets

  alarm_name          = "${local.prefix}-${each.key}-burn-rate-${local.burn_windows.long}m"
  alarm_description   = "Burn rate do SLO de ${var.slo_target_percent}% do alvo ${each.key} >= ${var.burn_rate_threshold} na janela de ${local.burn_windows.long} min (só alimenta o alarme composto)."
  evaluation_periods  = 1
  threshold           = var.burn_rate_threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"

  metric_query {
    id          = "success"
    return_data = false
    metric {
      namespace   = local.namespace
      metric_name = "CheckSuccess"
      dimensions  = { Target = each.key }
      period      = local.burn_windows.long * 60
      stat        = "Average"
    }
  }

  metric_query {
    id          = "burn_rate"
    expression  = local.burn_rate_expression
    label       = "Burn rate ${local.burn_windows.long}m"
    return_data = true
  }
}

resource "aws_cloudwatch_metric_alarm" "slo_burn_short" {
  provider = aws.alarms
  for_each = local.burn_targets

  alarm_name          = "${local.prefix}-${each.key}-burn-rate-${local.burn_windows.short}m"
  alarm_description   = "Burn rate do SLO de ${var.slo_target_percent}% do alvo ${each.key} >= ${var.burn_rate_threshold} na janela de ${local.burn_windows.short} min (só alimenta o alarme composto)."
  evaluation_periods  = 1
  threshold           = var.burn_rate_threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"

  metric_query {
    id          = "success"
    return_data = false
    metric {
      namespace   = local.namespace
      metric_name = "CheckSuccess"
      dimensions  = { Target = each.key }
      period      = local.burn_windows.short * 60
      stat        = "Average"
    }
  }

  metric_query {
    id          = "burn_rate"
    expression  = local.burn_rate_expression
    label       = "Burn rate ${local.burn_windows.short}m"
    return_data = true
  }
}

resource "aws_cloudwatch_composite_alarm" "slo_fast_burn" {
  provider = aws.alarms
  for_each = local.burn_targets

  alarm_name        = "${local.prefix}-${each.key}-slo-fast-burn"
  alarm_description = "O alvo ${each.key} está consumindo o orçamento de erro do SLO de ${var.slo_target_percent}% a >= ${var.burn_rate_threshold}x (janelas de ${local.burn_windows.long} e ${local.burn_windows.short} min)."
  alarm_rule        = "ALARM(\"${aws_cloudwatch_metric_alarm.slo_burn_long[each.key].alarm_name}\") AND ALARM(\"${aws_cloudwatch_metric_alarm.slo_burn_short[each.key].alarm_name}\")"
  alarm_actions     = [aws_sns_topic.alerts.arn]
  ok_actions        = [aws_sns_topic.alerts.arn]
}

# ------------------------------------------------------------------ burn rate lento (ticket)
#
# Segundo par do SRE Workbook: 6 h / 30 min com limiar 6 (5% do orçamento em 6 h). Pega o
# consumo lento que o par rápido não vê e abre um ticket (tópico tickets), sem página.

locals {
  slow_windows = {
    long  = var.slow_burn_long_window_minutes
    short = var.slow_burn_short_window_minutes
  }
}

resource "aws_cloudwatch_metric_alarm" "slo_slow_burn_long" {
  provider = aws.alarms
  for_each = local.slow_targets

  alarm_name          = "${local.prefix}-${each.key}-burn-rate-${local.slow_windows.long}m"
  alarm_description   = "Burn rate do SLO de ${var.slo_target_percent}% do alvo ${each.key} >= ${var.slow_burn_threshold} na janela de ${local.slow_windows.long} min (só alimenta o alarme composto lento)."
  evaluation_periods  = 1
  threshold           = var.slow_burn_threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"

  metric_query {
    id          = "success"
    return_data = false
    metric {
      namespace   = local.namespace
      metric_name = "CheckSuccess"
      dimensions  = { Target = each.key }
      period      = local.slow_windows.long * 60
      stat        = "Average"
    }
  }

  metric_query {
    id          = "burn_rate"
    expression  = local.burn_rate_expression
    label       = "Burn rate ${local.slow_windows.long}m"
    return_data = true
  }
}

resource "aws_cloudwatch_metric_alarm" "slo_slow_burn_short" {
  provider = aws.alarms
  for_each = local.slow_targets

  alarm_name          = "${local.prefix}-${each.key}-burn-rate-${local.slow_windows.short}m"
  alarm_description   = "Burn rate do SLO de ${var.slo_target_percent}% do alvo ${each.key} >= ${var.slow_burn_threshold} na janela de ${local.slow_windows.short} min (só alimenta o alarme composto lento)."
  evaluation_periods  = 1
  threshold           = var.slow_burn_threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"

  metric_query {
    id          = "success"
    return_data = false
    metric {
      namespace   = local.namespace
      metric_name = "CheckSuccess"
      dimensions  = { Target = each.key }
      period      = local.slow_windows.short * 60
      stat        = "Average"
    }
  }

  metric_query {
    id          = "burn_rate"
    expression  = local.burn_rate_expression
    label       = "Burn rate ${local.slow_windows.short}m"
    return_data = true
  }
}

resource "aws_cloudwatch_composite_alarm" "slo_slow_burn" {
  provider = aws.alarms
  for_each = local.slow_targets

  alarm_name        = "${local.prefix}-${each.key}-slo-slow-burn"
  alarm_description = "Ticket: o alvo ${each.key} está consumindo o orçamento de erro do SLO de ${var.slo_target_percent}% a >= ${var.slow_burn_threshold}x (janelas de ${local.slow_windows.long} e ${local.slow_windows.short} min)."
  alarm_rule        = "ALARM(\"${aws_cloudwatch_metric_alarm.slo_slow_burn_long[each.key].alarm_name}\") AND ALARM(\"${aws_cloudwatch_metric_alarm.slo_slow_burn_short[each.key].alarm_name}\")"
  alarm_actions     = [aws_sns_topic.tickets.arn]
  ok_actions        = [aws_sns_topic.tickets.arn]
}
