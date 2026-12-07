locals {
  target_names = [for t in var.targets : t.name]

  dashboard_widgets = [
    {
      type = "text", x = 0, y = 0, width = 24, height = 3
      properties = {
        markdown = join("\n", [
          "## ${local.prefix} — monitor de rede",
          "**SLO:** ${var.slo_target_percent}% das checagens de cada alvo bem-sucedidas em 30 dias (SLI = média de `CheckSuccess`).",
          "Checagem a cada ${var.check_interval_minutes} min; alarme de falha após ${var.failure_evaluation_periods} falhas seguidas.",
        ])
      }
    },
    {
      type = "metric", x = 0, y = 3, width = 12, height = 6
      properties = {
        title  = "Sucesso por alvo (1 = ok)"
        view   = "timeSeries"
        region = var.aws_region
        stat   = "Average"
        period = local.period
        yAxis  = { left = { min = 0, max = 1 } }
        metrics = [
          for name in local.target_names : [local.namespace, "CheckSuccess", "Target", name]
        ]
      }
    },
    {
      type = "metric", x = 12, y = 3, width = 12, height = 6
      properties = {
        title  = "Latência por alvo (ms)"
        view   = "timeSeries"
        region = var.aws_region
        stat   = "Average"
        period = local.period
        annotations = {
          horizontal = [{ label = "limiar padrão", value = var.default_latency_threshold_ms }]
        }
        metrics = [
          for name in local.target_names : [local.namespace, "CheckLatency", "Target", name]
        ]
      }
    },
    {
      type = "metric", x = 0, y = 9, width = 12, height = 6
      properties = {
        title                = "SLI de disponibilidade no período (objetivo ${var.slo_target_percent}%)"
        view                 = "singleValue"
        region               = var.aws_region
        stat                 = "Average"
        period               = 86400
        setPeriodToTimeRange = true
        metrics = [
          for name in local.target_names : [local.namespace, "CheckSuccess", "Target", name]
        ]
      }
    },
    {
      type = "metric", x = 12, y = 9, width = 12, height = 6
      properties = {
        title  = "Alvos com falha e saúde da Lambda"
        view   = "timeSeries"
        region = var.aws_region
        period = local.period
        metrics = [
          [local.namespace, "FailedTargets", { stat = "Maximum" }],
          ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.monitor.function_name, { stat = "Sum" }],
          ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.monitor.function_name, { stat = "Average", yAxis = "right" }],
        ]
      }
    },
    {
      type = "alarm", x = 0, y = 15, width = 24, height = 4
      properties = {
        title = "Alarmes"
        alarms = concat(
          [for a in aws_cloudwatch_metric_alarm.target_failing : a.arn],
          [for a in aws_cloudwatch_metric_alarm.target_latency : a.arn],
          [aws_cloudwatch_metric_alarm.lambda_errors.arn],
        )
      }
    },
  ]
}

resource "aws_cloudwatch_dashboard" "monitor" {
  dashboard_name = local.prefix
  dashboard_body = jsonencode({ widgets = local.dashboard_widgets })
}
