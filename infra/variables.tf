variable "project_name" {
  description = "Prefixo dos nomes dos recursos e valor da tag project."
  type        = string
  default     = "netdiag-monitor"

  validation {
    condition     = can(regex("^[a-z0-9-]{3,32}$", var.project_name))
    error_message = "Use 3-32 caracteres: letras minúsculas, dígitos e hífen."
  }
}

variable "env" {
  description = "Ambiente (tag env e sufixo dos nomes)."
  type        = string
  default     = "dev"
}

variable "aws_region" {
  description = "Região AWS."
  type        = string
  default     = "us-east-1"
}

variable "use_localstack" {
  description = "Aponta o provider para a LocalStack (credenciais falsas). false = conta real."
  type        = bool
  default     = false
}

variable "localstack_endpoint" {
  description = "URL da LocalStack quando use_localstack = true."
  type        = string
  default     = "http://localhost:4566"
}

variable "targets" {
  description = <<-EOT
    Alvos monitorados. type = "dns" (exige host), "http" (exige url), "tcp" (exige host e
    port) ou "tls" (exige host; port padrão 443). timeout em segundos; expected_status
    opcional (padrão: qualquer status < 400); latency_threshold_ms opcional sobrescreve
    default_latency_threshold_ms no alarme de latência (dns/http/tls); connect_threshold_ms
    opcional sobrescreve default_tcp_connect_threshold_ms no alarme de conexão lenta (tcp);
    cert_expiry_threshold_days opcional sobrescreve default_cert_expiry_threshold_days no
    alarme de vencimento do certificado (tls).
  EOT
  type = list(object({
    name                 = string
    type                 = string
    host                 = optional(string)
    url                  = optional(string)
    timeout              = optional(number, 3)
    expected_status      = optional(number)
    port                 = optional(number)
    latency_threshold_ms = optional(number)
    connect_threshold_ms = optional(number)

    cert_expiry_threshold_days = optional(number)
  }))
  default = [
    { name = "example-com-dns", type = "dns", host = "example.com" },
    { name = "example-com-http", type = "http", url = "https://example.com/", expected_status = 200 },
  ]

  validation {
    condition     = length(var.targets) > 0 && length(var.targets) == length(distinct([for t in var.targets : t.name]))
    error_message = "Informe ao menos um alvo e use nomes únicos."
  }

  validation {
    condition = alltrue([
      for t in var.targets :
      (t.type == "dns" && t.host != null) || (t.type == "http" && t.url != null) ||
      (t.type == "tcp" && t.host != null && t.port != null) || (t.type == "tls" && t.host != null)
    ])
    error_message = "Cada alvo deve ser type = \"dns\" com host, \"http\" com url, \"tcp\" com host e port ou \"tls\" com host (ICMP não é suportado na Lambda, ver ADR 0003)."
  }

  validation {
    condition = alltrue([
      for t in var.targets : t.port == null || (floor(coalesce(t.port, 0)) == t.port && coalesce(t.port, 0) >= 1 && coalesce(t.port, 0) <= 65535)
    ])
    error_message = "port deve ser um inteiro entre 1 e 65535."
  }

  validation {
    condition     = alltrue([for t in var.targets : can(regex("^[A-Za-z0-9._-]{1,64}$", t.name))])
    error_message = "Nomes de alvo: 1-64 caracteres entre letras, dígitos, ponto, hífen e sublinhado."
  }
}

variable "check_interval_minutes" {
  description = "Intervalo entre execuções (também é o período dos alarmes)."
  type        = number
  default     = 5

  validation {
    condition     = var.check_interval_minutes >= 1 && var.check_interval_minutes <= 60
    error_message = "Use entre 1 e 60 minutos."
  }
}

variable "schedule_enabled" {
  description = "Liga/desliga a regra agendada sem destruir nada."
  type        = bool
  default     = true
}

variable "failure_evaluation_periods" {
  description = "Quantas checagens consecutivas com falha disparam o alarme de falha."
  type        = number
  default     = 3
}

variable "default_latency_threshold_ms" {
  description = "Limiar padrão (média, em ms) do alarme de latência alta."
  type        = number
  default     = 1000
}

variable "default_tcp_connect_threshold_ms" {
  description = "Limiar padrão (média, em ms) do alarme de conexão TCP lenta."
  type        = number
  default     = 300
}

variable "default_cert_expiry_threshold_days" {
  description = "Limiar padrão (dias restantes) do alarme de vencimento do certificado TLS."
  type        = number
  default     = 14

  validation {
    condition     = var.default_cert_expiry_threshold_days > 0
    error_message = "Use um número positivo de dias."
  }
}

variable "alarm_email" {
  description = "E-mail que assina o tópico SNS de alertas (vazio = sem assinatura)."
  type        = string
  default     = ""
}

variable "ticket_email" {
  description = "E-mail que assina o tópico SNS de tickets (burn rate lento, vencimento de certificado). Vazio = sem assinatura."
  type        = string
  default     = ""
}

variable "log_retention_days" {
  description = "Retenção do grupo de logs da Lambda."
  type        = number
  default     = 14
}

variable "lambda_timeout_seconds" {
  description = "Timeout da Lambda. As checagens são sequenciais: mantenha acima da soma dos timeouts dos alvos."
  type        = number
  default     = 60
}

variable "slo_target_percent" {
  description = "Objetivo de disponibilidade por alvo (dashboard e alarmes de burn rate)."
  type        = number
  default     = 99

  validation {
    condition     = var.slo_target_percent > 0 && var.slo_target_percent < 100
    error_message = "O SLO deve estar entre 0 e 100 (exclusivo): com 100% não há orçamento de erro."
  }
}

variable "burn_rate_alarm_enabled" {
  description = "Cria os alarmes de burn rate (multi-janela) do SLO por alvo."
  type        = bool
  default     = true
}

variable "burn_rate_threshold" {
  description = "Burn rate que dispara o alarme rápido (14.4 = 2% do orçamento de 30 dias em 1 h)."
  type        = number
  default     = 14.4

  validation {
    condition     = var.burn_rate_threshold > 0 && var.burn_rate_threshold * (100 - var.slo_target_percent) <= 100
    error_message = "burn_rate_threshold × (1 − SLO) deve ficar entre 0 e 1; acima disso o alarme é inalcançável."
  }
}

variable "burn_rate_long_window_minutes" {
  description = "Janela longa do burn rate (relevância do consumo)."
  type        = number
  default     = 60

  validation {
    condition     = var.burn_rate_long_window_minutes >= 1 && floor(var.burn_rate_long_window_minutes) == var.burn_rate_long_window_minutes
    error_message = "Use um número inteiro de minutos."
  }
}

variable "burn_rate_short_window_minutes" {
  description = "Janela curta do burn rate (o consumo ainda está acontecendo)."
  type        = number
  default     = 5

  validation {
    condition = (
      floor(var.burn_rate_short_window_minutes) == var.burn_rate_short_window_minutes &&
      var.burn_rate_short_window_minutes < var.burn_rate_long_window_minutes &&
      var.burn_rate_short_window_minutes >= var.check_interval_minutes
    )
    error_message = "A janela curta deve ser inteira, menor que a longa e não menor que check_interval_minutes."
  }
}

# ------------------------------------------------------------------ burn rate lento (ticket)

variable "slow_burn_alarm_enabled" {
  description = "Cria o par lento de burn rate (ticket) por alvo."
  type        = bool
  default     = true
}

variable "slow_burn_threshold" {
  description = "Burn rate do alarme lento (6 = 5% do orçamento de 30 dias em 6 h)."
  type        = number
  default     = 6

  validation {
    condition     = var.slow_burn_threshold > 0 && var.slow_burn_threshold * (100 - var.slo_target_percent) <= 100
    error_message = "slow_burn_threshold × (1 − SLO) deve ficar entre 0 e 1; acima disso o alarme é inalcançável."
  }
}

variable "slow_burn_long_window_minutes" {
  description = "Janela longa do burn rate lento."
  type        = number
  default     = 360

  validation {
    condition = (
      floor(var.slow_burn_long_window_minutes) == var.slow_burn_long_window_minutes &&
      var.slow_burn_long_window_minutes > var.burn_rate_long_window_minutes &&
      var.slow_burn_long_window_minutes <= 1440
    )
    error_message = "A janela longa lenta deve ser inteira, maior que burn_rate_long_window_minutes e de no máximo 1440 min (1 dia)."
  }
}

variable "slow_burn_short_window_minutes" {
  description = "Janela curta do burn rate lento."
  type        = number
  default     = 30

  validation {
    condition = (
      floor(var.slow_burn_short_window_minutes) == var.slow_burn_short_window_minutes &&
      var.slow_burn_short_window_minutes < var.slow_burn_long_window_minutes &&
      var.slow_burn_short_window_minutes > var.burn_rate_short_window_minutes
    )
    error_message = "A janela curta lenta deve ser inteira, menor que a longa lenta e maior que burn_rate_short_window_minutes (os nomes dos alarmes não podem colidir)."
  }
}
