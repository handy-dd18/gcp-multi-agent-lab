variable "project_id" {
  type        = string
  description = "GCP project ID. Set it with TF_VAR_project_id or terraform.tfvars (not committed)."
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "name_prefix" {
  type        = string
  default     = "lab-a04"
  description = "Prefix of every resource in this folder, so it never collides with other articles."
}

# Roles removed from an agent for the auth_denied measurement (T-22).
# Format: { agent => [role keys to withhold] }. Empty means the full least-privilege set.
variable "withheld_roles" {
  type        = map(list(string))
  default     = {}
  description = "Role keys (see local.agent_roles) withheld per agent, to measure how the failure looks."
}
