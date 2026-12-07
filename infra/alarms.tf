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

# Latência alta: Average(CheckLatency) acima do limiar em 2 de 3 períodos. Dado ausente não
# conta (falha já é coberta pelo alarme acima).
resource "aws_cloudwatch_metric_alarm" "target_latency" {
  provider = aws.alarms
  for_each = local.targets_by_name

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
