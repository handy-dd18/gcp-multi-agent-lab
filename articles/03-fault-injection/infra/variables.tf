variable "project_id" {
  description = "GCP project ID."
  type        = string
}

variable "region" {
  description = "Region of the Agent Runtime resource."
  type        = string
  default     = "us-central1"
}

variable "name_prefix" {
  description = "Prefix of every resource this folder creates. Distinct from the other articles'."
  type        = string
  default     = "a03-fault"
}

variable "custom_role_suffix" {
  description = "Suffix of the custom role ID. A deleted custom role's ID cannot be reused for 7 days, so change it to re-create the role sooner."
  type        = string
  default     = "V1"
}

variable "grant_caller_role" {
  description = "false removes the caller's role. This is the auth_denied injection; true restores it."
  type        = bool
  default     = true
}

variable "caller_impersonators" {
  description = "Principals that may act as the caller service account (e.g. [\"user:you@example.com\"]). They run the experiment as the caller."
  type        = list(string)
  default     = []
}

variable "deployer_members" {
  description = "Principals allowed to attach the runtime service account when deploying."
  type        = list(string)
  default     = []
}
