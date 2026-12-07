# Testes do plano sem nenhuma nuvem: o provider AWS é substituído por um mock.
# Rode com: terraform -chdir=infra test

mock_provider "aws" {
  alias = "alarms"
  mock_resource "aws_cloudwatch_metric_alarm" {
    defaults = { arn = "arn:aws:cloudwatch:us-east-1:000000000000:alarm:mock" }
  }
  mock_resource "aws_cloudwatch_composite_alarm" {
    defaults = { arn = "arn:aws:cloudwatch:us-east-1:000000000000:alarm:mock-composite" }
  }
}

mock_provider "aws" {
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:us-east-1:000000000000:log-group:/aws/lambda/netdiag-monitor-dev" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:000000000000:netdiag-monitor-dev-alerts" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::000000000000:role/netdiag-monitor-dev-lambda" }
  }
  mock_resource "aws_lambda_function" {
    defaults = { arn = "arn:aws:lambda:us-east-1:000000000000:function:netdiag-monitor-dev" }
  }
  mock_resource "aws_cloudwatch_event_rule" {
    defaults = { arn = "arn:aws:events:us-east-1:000000000000:rule/netdiag-monitor-dev-schedule" }
  }
  mock_resource "aws_cloudwatch_metric_alarm" {
    defaults = { arn = "arn:aws:cloudwatch:us-east-1:000000000000:alarm:mock" }
  }
}

variables {
  targets = [
    { name = "example-dns", type = "dns", host = "example.com" },
    { name = "example-http", type = "http", url = "https://example.com/", latency_threshold_ms = 500 },
  ]
}

run "alarmes_por_alvo_notificam_o_sns" {
  command = apply

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.target_failing) == 2 && length(aws_cloudwatch_metric_alarm.target_latency) == 2
    error_message = "Esperados um alarme de falha e um de latência por alvo."
  }

  assert {
    condition = alltrue([
      for a in concat(values(aws_cloudwatch_metric_alarm.target_failing), values(aws_cloudwatch_metric_alarm.target_latency), [aws_cloudwatch_metric_alarm.lambda_errors]) :
      a.alarm_actions == toset([aws_sns_topic.alerts.arn]) && a.ok_actions == toset([aws_sns_topic.alerts.arn])
    ])
    error_message = "Todos os alarmes devem notificar o tópico SNS (alarme e normalização)."
  }

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.target_failing["example-dns"].metric_name == "CheckSuccess" &&
      aws_cloudwatch_metric_alarm.target_failing["example-dns"].statistic == "Minimum" &&
      aws_cloudwatch_metric_alarm.target_failing["example-dns"].evaluation_periods == 3 &&
      aws_cloudwatch_metric_alarm.target_failing["example-dns"].datapoints_to_alarm == 3 &&
      aws_cloudwatch_metric_alarm.target_failing["example-dns"].treat_missing_data == "breaching" &&
      aws_cloudwatch_metric_alarm.target_failing["example-dns"].dimensions["Target"] == "example-dns"
    )
    error_message = "Alarme de falha deve exigir 3 falhas consecutivas e tratar ausência de dado como falha."
  }

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.target_latency["example-http"].threshold == 500 &&
      aws_cloudwatch_metric_alarm.target_latency["example-dns"].threshold == 1000
    )
    error_message = "Limiar de latência deve usar o do alvo ou o padrão."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.lambda_errors.namespace == "AWS/Lambda" && aws_cloudwatch_metric_alarm.lambda_errors.metric_name == "Errors"
    error_message = "Deve existir alarme de erro da Lambda."
  }
}

run "agendamento_padrao_a_cada_5_minutos" {
  command = apply

  assert {
    condition     = aws_cloudwatch_event_rule.schedule.schedule_expression == "rate(5 minutes)" && aws_cloudwatch_event_rule.schedule.state == "ENABLED"
    error_message = "A regra padrão deve rodar a cada 5 minutos."
  }

  assert {
    condition     = aws_cloudwatch_event_target.lambda.arn == aws_lambda_function.monitor.arn
    error_message = "O alvo da regra deve ser a Lambda."
  }

  assert {
    condition     = aws_lambda_permission.events.principal == "events.amazonaws.com" && aws_lambda_permission.events.source_arn == aws_cloudwatch_event_rule.schedule.arn
    error_message = "Só a regra agendada pode invocar a Lambda."
  }
}

run "agendamento_de_1_minuto_no_singular" {
  command = plan

  variables {
    check_interval_minutes = 1
  }

  assert {
    condition     = aws_cloudwatch_event_rule.schedule.schedule_expression == "rate(1 minute)"
    error_message = "rate() exige 'minute' no singular para 1."
  }
}

run "iam_de_menor_privilegio" {
  command = apply

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement :
      !contains(flatten([s.Action]), "*") && !contains(flatten([s.Action]), "logs:*") && !contains(flatten([s.Action]), "cloudwatch:*")
    ])
    error_message = "A política não pode usar curingas em Action."
  }

  assert {
    condition = (
      [for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s if s.Sid == "PutOwnMetrics"][0].Condition.StringEquals["cloudwatch:namespace"] == "NetDiagMonitor"
    )
    error_message = "PutMetricData deve ser limitado ao namespace NetDiagMonitor."
  }

  assert {
    condition     = [for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : s if s.Sid == "WriteOwnLogs"][0].Resource == "${aws_cloudwatch_log_group.lambda.arn}:*"
    error_message = "Logs só no grupo da própria Lambda."
  }
}

run "lambda_recebe_alvos_sem_nulos" {
  command = apply

  assert {
    condition = jsondecode(aws_lambda_function.monitor.environment[0].variables.TARGETS_JSON) == [
      { name = "example-dns", type = "dns", host = "example.com", timeout = 3 },
      { name = "example-http", type = "http", url = "https://example.com/", timeout = 3 },
    ]
    error_message = "TARGETS_JSON deve conter só atributos definidos (sem nulos nem latency_threshold_ms)."
  }

  assert {
    condition     = aws_lambda_function.monitor.runtime == "python3.13" && aws_lambda_function.monitor.handler == "netdiag_monitor.handler.lambda_handler"
    error_message = "Runtime/handler inesperados."
  }
}

run "dashboard_tem_metricas_dos_alvos_e_alarmes" {
  command = apply

  assert {
    condition     = length(jsondecode(aws_cloudwatch_dashboard.monitor.dashboard_body).widgets) == 7
    error_message = "Sem alvos tcp, o dashboard deve ter 7 widgets (inclui o de burn rate, sem o de TCP)."
  }

  assert {
    condition     = length([for w in jsondecode(aws_cloudwatch_dashboard.monitor.dashboard_body).widgets : w if w.type == "alarm"][0].properties.alarms) == 7
    error_message = "Widget de alarmes deve listar falha, latência e burn rate (composto) por alvo + erro da Lambda."
  }
}

run "tipo_icmp_e_rejeitado" {
  command = plan

  variables {
    targets = [{ name = "ping", type = "icmp", host = "192.0.2.1" }]
  }

  expect_failures = [var.targets]
}

run "nomes_duplicados_sao_rejeitados" {
  command = plan

  variables {
    targets = [
      { name = "dup", type = "dns", host = "example.com" },
      { name = "dup", type = "dns", host = "example.org" },
    ]
  }

  expect_failures = [var.targets]
}

run "tags_padrao_no_provider" {
  command = plan

  assert {
    condition     = local.tags == { project = "netdiag-monitor", env = "dev", "managed-by" = "terraform" }
    error_message = "Tags padrão project/env/managed-by."
  }
}

run "assinatura_de_email_opcional" {
  command = apply

  variables {
    alarm_email = "alertas@example.com"
  }

  assert {
    condition     = length(aws_sns_topic_subscription.email) == 1 && aws_sns_topic_subscription.email[0].protocol == "email"
    error_message = "Com alarm_email deve existir assinatura por e-mail."
  }
}

# ------------------------------------------------------------------ alvos TCP

run "alvo_tcp_tem_alarme_proprio" {
  command = apply

  variables {
    targets = [
      { name = "example-dns", type = "dns", host = "example.com" },
      { name = "db-tcp", type = "tcp", host = "192.0.2.20", port = 5432, connect_threshold_ms = 200 },
      { name = "https-tcp", type = "tcp", host = "example.com", port = 443, timeout = 2 },
    ]
  }

  assert {
    condition     = keys(aws_cloudwatch_metric_alarm.target_latency) == ["example-dns"]
    error_message = "Alarme de CheckLatency só para alvos dns/http."
  }

  assert {
    condition     = toset(keys(aws_cloudwatch_metric_alarm.target_tcp_connect)) == toset(["db-tcp", "https-tcp"])
    error_message = "Cada alvo tcp deve ter o alarme de conexão lenta."
  }

  assert {
    condition = (
      aws_cloudwatch_metric_alarm.target_tcp_connect["db-tcp"].alarm_name == "netdiag-monitor-dev-db-tcp-tcp-connect-slow" &&
      aws_cloudwatch_metric_alarm.target_tcp_connect["db-tcp"].metric_name == "TcpConnectTime" &&
      aws_cloudwatch_metric_alarm.target_tcp_connect["db-tcp"].threshold == 200 &&
      aws_cloudwatch_metric_alarm.target_tcp_connect["https-tcp"].threshold == 300 &&
      aws_cloudwatch_metric_alarm.target_tcp_connect["db-tcp"].treat_missing_data == "notBreaching" &&
      aws_cloudwatch_metric_alarm.target_tcp_connect["db-tcp"].alarm_actions == toset([aws_sns_topic.alerts.arn])
    )
    error_message = "Alarme TCP: métrica TcpConnectTime, limiar do alvo ou padrão de 300 ms, notifica o SNS."
  }

  assert {
    condition     = length(aws_cloudwatch_metric_alarm.target_failing) == 3
    error_message = "Alvos tcp também têm o alarme de falha consecutiva (SLI comum)."
  }

  assert {
    condition = jsondecode(aws_lambda_function.monitor.environment[0].variables.TARGETS_JSON)[1] == {
      name = "db-tcp", type = "tcp", host = "192.0.2.20", port = 5432, timeout = 3
    }
    error_message = "TARGETS_JSON do alvo tcp deve levar a porta e omitir connect_threshold_ms."
  }

  assert {
    condition = length([
      for w in jsondecode(aws_cloudwatch_dashboard.monitor.dashboard_body).widgets : w
      if w.type == "metric" && strcontains(w.properties.title, "TCP")
    ]) == 1
    error_message = "Com alvos tcp, o dashboard deve ter o widget de tempo de conexão TCP."
  }
}

run "alvo_tcp_sem_porta_e_rejeitado" {
  command = plan

  variables {
    targets = [{ name = "t", type = "tcp", host = "example.com" }]
  }

  expect_failures = [var.targets]
}

run "alvo_tcp_com_porta_invalida_e_rejeitado" {
  command = plan

  variables {
    targets = [{ name = "t", type = "tcp", host = "example.com", port = 70000 }]
  }

  expect_failures = [var.targets]
}

# ------------------------------------------------------------------ burn rate do SLO

run "burn_rate_multi_janela" {
  command = apply

  assert {
    condition = alltrue([
      for k, a in aws_cloudwatch_metric_alarm.slo_burn_long :
      a.threshold == 14.4 && a.comparison_operator == "GreaterThanOrEqualToThreshold" &&
      a.evaluation_periods == 1 && a.treat_missing_data == "notBreaching" &&
      [for q in a.metric_query : q.metric[0].period if q.id == "success"][0] == 3600 &&
      [for q in a.metric_query : q.metric[0].stat if q.id == "success"][0] == "Average" &&
      [for q in a.metric_query : q.metric[0].metric_name if q.id == "success"][0] == "CheckSuccess" &&
      [for q in a.metric_query : q.expression if q.id == "burn_rate"][0] == "(1 - success) * 100 / (100 - 99)"
    ])
    error_message = "Janela longa: 1 h, Average(CheckSuccess), burn rate = (1 - SLI) / (1 - SLO) >= 14.4."
  }

  assert {
    condition = alltrue([
      for k, a in aws_cloudwatch_metric_alarm.slo_burn_short :
      a.threshold == 14.4 &&
      [for q in a.metric_query : q.metric[0].period if q.id == "success"][0] == 300
    ])
    error_message = "Janela curta: 5 min com o mesmo limiar."
  }

  assert {
    condition = alltrue([
      for a in concat(values(aws_cloudwatch_metric_alarm.slo_burn_long), values(aws_cloudwatch_metric_alarm.slo_burn_short)) :
      try(length(a.alarm_actions), 0) == 0 && try(length(a.ok_actions), 0) == 0
    ])
    error_message = "Só o alarme composto notifica; as janelas isoladas não."
  }

  assert {
    condition = (
      aws_cloudwatch_composite_alarm.slo_fast_burn["example-http"].alarm_name == "netdiag-monitor-dev-example-http-slo-fast-burn" &&
      aws_cloudwatch_composite_alarm.slo_fast_burn["example-http"].alarm_rule == "ALARM(\"netdiag-monitor-dev-example-http-burn-rate-60m\") AND ALARM(\"netdiag-monitor-dev-example-http-burn-rate-5m\")" &&
      aws_cloudwatch_composite_alarm.slo_fast_burn["example-http"].alarm_actions == toset([aws_sns_topic.alerts.arn]) &&
      aws_cloudwatch_composite_alarm.slo_fast_burn["example-http"].ok_actions == toset([aws_sns_topic.alerts.arn])
    )
    error_message = "Composto: ALARM(longo) AND ALARM(curto), notificando o SNS."
  }
}

run "burn_rate_com_slo_e_janelas_customizados" {
  command = plan

  variables {
    slo_target_percent             = 99.5
    burn_rate_threshold            = 6
    burn_rate_long_window_minutes  = 360
    burn_rate_short_window_minutes = 30
  }

  assert {
    condition = (
      [for q in aws_cloudwatch_metric_alarm.slo_burn_long["example-dns"].metric_query : q.expression if q.id == "burn_rate"][0] == "(1 - success) * 100 / (100 - 99.5)" &&
      [for q in aws_cloudwatch_metric_alarm.slo_burn_long["example-dns"].metric_query : q.metric[0].period if q.id == "success"][0] == 21600 &&
      [for q in aws_cloudwatch_metric_alarm.slo_burn_short["example-dns"].metric_query : q.metric[0].period if q.id == "success"][0] == 1800 &&
      aws_cloudwatch_metric_alarm.slo_burn_long["example-dns"].threshold == 6
    )
    error_message = "SLO, limiar e janelas devem vir das variáveis."
  }
}

run "burn_rate_inalcancavel_e_rejeitado" {
  command = plan

  variables {
    burn_rate_threshold = 200
  }

  expect_failures = [var.burn_rate_threshold]
}

run "janela_curta_maior_que_a_longa_e_rejeitada" {
  command = plan

  variables {
    burn_rate_long_window_minutes  = 30
    burn_rate_short_window_minutes = 60
  }

  expect_failures = [var.burn_rate_short_window_minutes]
}

run "janela_curta_menor_que_o_intervalo_e_rejeitada" {
  command = plan

  variables {
    check_interval_minutes         = 10
    burn_rate_short_window_minutes = 5
  }

  expect_failures = [var.burn_rate_short_window_minutes]
}

run "burn_rate_desligado" {
  command = plan

  variables {
    burn_rate_alarm_enabled = false
  }

  assert {
    condition = (
      length(aws_cloudwatch_metric_alarm.slo_burn_long) == 0 &&
      length(aws_cloudwatch_metric_alarm.slo_burn_short) == 0 &&
      length(aws_cloudwatch_composite_alarm.slo_fast_burn) == 0
    )
    error_message = "Com burn_rate_alarm_enabled = false nenhum alarme de burn rate é criado."
  }
}
