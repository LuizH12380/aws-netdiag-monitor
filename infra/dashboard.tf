locals {
  target_names     = [for t in var.targets : t.name]
  tcp_target_names = [for t in var.targets : t.name if t.type == "tcp"]
  tls_target_names = [for t in var.targets : t.name if t.type == "tls"]

  # Burn rate na janela longa: uma expressão por alvo sobre Average(CheckSuccess) oculto.
  burn_rate_metrics = flatten([
    for i, name in local.target_names : [
      [local.namespace, "CheckSuccess", "Target", name, { id = "s${i}", visible = false, stat = "Average" }],
      [{ expression = "(1 - s${i}) * 100 / (100 - ${var.slo_target_percent})", label = name, id = "b${i}" }],
    ]
  ])

  tcp_widgets = length(local.tcp_target_names) == 0 ? [] : [
    {
      type = "metric", x = 0, y = 21, width = 24, height = 6
      properties = {
        title  = "Tempo de conexão TCP por alvo (ms)"
        view   = "timeSeries"
        region = var.aws_region
        stat   = "Average"
        period = local.period
        annotations = {
          horizontal = [{ label = "limiar padrão", value = var.default_tcp_connect_threshold_ms }]
        }
        metrics = [
          for name in local.tcp_target_names : [local.namespace, "TcpConnectTime", "Target", name]
        ]
      }
    },
  ]

  tls_widgets = length(local.tls_target_names) == 0 ? [] : [
    {
      type = "metric", x = 0, y = 31, width = 24, height = 6
      properties = {
        title  = "Dias até o vencimento do certificado TLS"
        view   = "timeSeries"
        region = var.aws_region
        stat   = "Minimum"
        period = local.period
        yAxis  = { left = { min = 0 } }
        annotations = {
          horizontal = [{ label = "limiar padrão", value = var.default_cert_expiry_threshold_days }]
        }
        metrics = [
          for name in local.tls_target_names : [local.namespace, "TlsCertDaysToExpiry", "Target", name]
        ]
      }
    },
  ]

  dashboard_widgets = concat([
    {
      type = "text", x = 0, y = 0, width = 24, height = 3
      properties = {
        markdown = join("\n", [
          "## ${local.prefix} — monitor de rede",
          "**SLO:** ${var.slo_target_percent}% das checagens de cada alvo bem-sucedidas em 30 dias (SLI = média de `CheckSuccess`).",
          "Checagem a cada ${var.check_interval_minutes} min; alarme de falha após ${var.failure_evaluation_periods} falhas seguidas.",
          "**Burn rate** = (1 − SLI) / (1 − SLO); página quando ≥ ${var.burn_rate_threshold} em ${var.burn_rate_long_window_minutes} min **e** em ${var.burn_rate_short_window_minutes} min; ticket quando ≥ ${var.slow_burn_threshold} em ${var.slow_burn_long_window_minutes} min **e** em ${var.slow_burn_short_window_minutes} min.",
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
      type = "metric", x = 0, y = 15, width = 24, height = 6
      properties = {
        title  = "Burn rate do orçamento de erro (janela de ${var.burn_rate_long_window_minutes} min)"
        view   = "timeSeries"
        region = var.aws_region
        period = var.burn_rate_long_window_minutes * 60
        annotations = {
          horizontal = [
            { label = "alarme rápido (página)", value = var.burn_rate_threshold },
            { label = "alarme lento (ticket)", value = var.slow_burn_threshold },
            { label = "consumo exato em 30 dias", value = 1 },
          ]
        }
        metrics = local.burn_rate_metrics
      }
    },
    {
      type = "alarm", x = 0, y = 27, width = 24, height = 4
      properties = {
        title = "Alarmes"
        alarms = concat(
          [for a in aws_cloudwatch_metric_alarm.target_failing : a.arn],
          [for a in aws_cloudwatch_metric_alarm.target_latency : a.arn],
          [for a in aws_cloudwatch_metric_alarm.target_tcp_connect : a.arn],
          [for a in aws_cloudwatch_metric_alarm.target_cert_expiry : a.arn],
          [for a in aws_cloudwatch_composite_alarm.slo_fast_burn : a.arn],
          [for a in aws_cloudwatch_composite_alarm.slo_slow_burn : a.arn],
          [aws_cloudwatch_metric_alarm.lambda_errors.arn],
        )
      }
    },
  ], local.tcp_widgets, local.tls_widgets)
}

resource "aws_cloudwatch_dashboard" "monitor" {
  dashboard_name = local.prefix
  dashboard_body = jsonencode({ widgets = local.dashboard_widgets })
}
