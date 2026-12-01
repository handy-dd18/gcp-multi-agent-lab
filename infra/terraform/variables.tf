variable "project_id" {
  description = "GCP project ID."
  type        = string
}

variable "region" {
  description = "Region of the Agent Runtime resource (and Artifact Registry if enabled)."
  type        = string
  default     = "us-central1"
}

variable "env_name" {
  description = "Environment name used for resource naming and labels."
  type        = string
  default     = "dev"
}

variable "runtime_service_account_id" {
  description = "Account ID of the service account the agent runs as."
  type        = string
  default     = "sample-agent-runtime"
}

variable "deployer_members" {
  description = "Principals allowed to deploy as the runtime SA (e.g. [\"user:you@example.com\"]). Leave empty if deployers are project owners."
  type        = list(string)
  default     = []
}

variable "enable_artifact_registry" {
  description = "Create an Artifact Registry repo for `deploy --mode image`. Not needed for the default Dockerfile source deployment."
  type        = bool
  default     = false
}

variable "artifact_registry_keep_count" {
  description = "Number of most recent image versions kept by the cleanup policy."
  type        = number
  default     = 3
}

variable "enable_mcp_secret" {
  description = "Create a Secret Manager secret that holds MCP_SERVERS_JSON for the runtime."
  type        = bool
  default     = false
}

variable "billing_account_id" {
  description = "Billing account ID (XXXXXX-XXXXXX-XXXXXX). When set, a monthly budget alert is created."
  type        = string
  default     = ""
}

variable "budget_amount" {
  description = "Monthly budget amount (in budget_currency) for the alert."
  type        = number
  default     = 3000
}

variable "budget_currency" {
  description = "Currency of the billing account. Must match the billing account's currency."
  type        = string
  default     = "JPY"
}
