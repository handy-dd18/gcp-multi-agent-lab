variable "project_id" {
  type        = string
  description = "GCP project ID. Set it with TF_VAR_project_id or terraform.tfvars (not committed)."
}

variable "region" {
  type    = string
  default = "us-central1"
}
