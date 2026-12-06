variable "project_id" {
  type        = string
  description = "GCP project ID. Set it with TF_VAR_project_id (not committed)."
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "suffix" {
  type        = string
  default     = "a05"
  description = "Article number suffix, so that resources do not collide with other articles."
}
