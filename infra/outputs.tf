output "function_name" {
  description = "Nome da Lambda do monitor."
  value       = aws_lambda_function.monitor.function_name
}

output "log_group_name" {
  description = "Grupo de logs JSON da Lambda."
  value       = aws_cloudwatch_log_group.lambda.name
}

output "schedule_rule_name" {
  description = "Regra agendada do EventBridge."
  value       = aws_cloudwatch_event_rule.schedule.name
}

output "sns_topic_arn" {
  description = "Tópico SNS que recebe os alarmes."
  value       = aws_sns_topic.alerts.arn
}

output "dashboard_name" {
  description = "Dashboard do CloudWatch."
  value       = aws_cloudwatch_dashboard.monitor.dashboard_name
}

output "metric_namespace" {
  description = "Namespace das métricas customizadas."
  value       = local.namespace
}

output "alarm_names" {
  description = "Todos os alarmes criados."
  value = concat(
    [for a in aws_cloudwatch_metric_alarm.target_failing : a.alarm_name],
    [for a in aws_cloudwatch_metric_alarm.target_latency : a.alarm_name],
    [for a in aws_cloudwatch_metric_alarm.target_tcp_connect : a.alarm_name],
    [for a in aws_cloudwatch_metric_alarm.target_cert_expiry : a.alarm_name],
    [for a in aws_cloudwatch_metric_alarm.slo_burn_long : a.alarm_name],
    [for a in aws_cloudwatch_metric_alarm.slo_burn_short : a.alarm_name],
    [for a in aws_cloudwatch_metric_alarm.slo_slow_burn_long : a.alarm_name],
    [for a in aws_cloudwatch_metric_alarm.slo_slow_burn_short : a.alarm_name],
    [aws_cloudwatch_metric_alarm.lambda_errors.alarm_name],
  )
}

output "composite_alarm_names" {
  description = "Alarmes compostos de burn rate do SLO (os que notificam): rápidos (página) e lentos (ticket)."
  value = concat(
    [for a in aws_cloudwatch_composite_alarm.slo_fast_burn : a.alarm_name],
    [for a in aws_cloudwatch_composite_alarm.slo_slow_burn : a.alarm_name],
  )
}

output "ticket_topic_arn" {
  description = "Tópico SNS dos alertas de ticket (burn rate lento, vencimento de certificado)."
  value       = aws_sns_topic.tickets.arn
}
