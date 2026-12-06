variable "project_id" {
  type        = string
  description = "Set in terraform.tfvars (ignored by git); never commit it."
}

variable "region" {
  type    = string
  default = "asia-northeast1"
}

variable "name_prefix" {
  type        = string
  default     = "lab-a02"
  description = "Article-specific prefix (REQ-ART-02)."
}

variable "tier" {
  type        = string
  description = "Machine tier. Check the official pricing page before choosing (design 8)."
}
