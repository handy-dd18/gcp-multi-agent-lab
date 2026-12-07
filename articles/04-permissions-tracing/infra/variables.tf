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

variable "deployer_members" {
  type        = list(string)
  default     = []
  description = "Principals that deploy an agent as one of these SAs (iam.serviceAccountUser). Empty if they are project owners."
}

variable "impersonators" {
  type        = list(string)
  default     = []
  description = "Principals that may impersonate the orchestrator SA (serviceAccountTokenCreator), to call an agent as that SA from a workstation."
}

# Permissions of the state_user custom role. Overridden to find the minimum set (T-22e).
variable "state_permissions" {
  type = list(string)
  default = [
    "aiplatform.sessions.create", "aiplatform.sessions.get", "aiplatform.sessions.list",
    "aiplatform.sessions.update", "aiplatform.sessionEvents.append", "aiplatform.sessionEvents.list",
    "aiplatform.memories.generate", "aiplatform.memories.retrieve",
  ]
}
