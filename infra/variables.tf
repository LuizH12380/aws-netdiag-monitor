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
    Alvos monitorados. type = "dns" (exige host) ou "http" (exige url). timeout em segundos;
    expected_status opcional (padrão: qualquer status < 400); latency_threshold_ms opcional
    sobrescreve default_latency_threshold_ms no alarme de latência do alvo.
  EOT
  type = list(object({
    name                 = string
    type                 = string
    host                 = optional(string)
    url                  = optional(string)
    timeout              = optional(number, 3)
    expected_status      = optional(number)
    latency_threshold_ms = optional(number)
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
      (t.type == "dns" && t.host != null) || (t.type == "http" && t.url != null)
    ])
    error_message = "Cada alvo deve ser type = \"dns\" com host ou type = \"http\" com url (ICMP não é suportado na Lambda, ver ADR 0003)."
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

variable "alarm_email" {
  description = "E-mail que assina o tópico SNS de alertas (vazio = sem assinatura)."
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
  description = "Objetivo de disponibilidade por alvo (exibido no dashboard)."
  type        = number
  default     = 99
}
