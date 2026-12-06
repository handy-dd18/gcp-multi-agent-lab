variable "project_id" {
  type        = string
  description = "Set in terraform.tfvars (ignored by git). Never commit it."
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "prefix" {
  type        = string
  default     = "lab-a02"
  description = "Article-specific prefix on every resource name (REQ-ART-02)."
}

variable "deployer_member" {
  type        = string
  description = "IAM member of the person who deploys, e.g. user:name@example.com. Set in terraform.tfvars."
}
