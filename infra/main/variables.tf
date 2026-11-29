variable "region" {
  type    = string
  default = "eu-central-1"
}

variable "alert_email" {
  type        = string
  description = "Receives budget alerts"
}

variable "monthly_budget_usd" {
  type    = number
  default = 40
}
