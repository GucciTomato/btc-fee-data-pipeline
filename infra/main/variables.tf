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

variable "availability_zone" {
  type    = string
  default = "eu-central-1a"
}

variable "instance_type" {
  type    = string
  default = "t4g.medium"
}

variable "cpu_credits" {
  type        = string
  default     = "unlimited"
  description = "unlimited during the initial sync, standard afterwards"
}

variable "data_volume_gb" {
  type    = number
  default = 40
}
