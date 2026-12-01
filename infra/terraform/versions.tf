terraform {
  required_version = ">= 1.9"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 6.0, < 8.0"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = ">= 6.0, < 8.0"
    }
  }

  # Local state by default (single developer, no extra cost).
  # For team use, switch to a GCS backend:
  # backend "gcs" {
  #   bucket = "<project>-tfstate"
  #   prefix = "gcp-aiagent-adk-sample"
  # }
}

# Credentials: ADC from `gcloud auth application-default login`.
# billing_project/user_project_override make user ADC work for APIs that need a quota project
# (e.g. Billing Budgets).
provider "google" {
  project               = var.project_id
  region                = var.region
  billing_project       = var.project_id
  user_project_override = true
}

provider "google-beta" {
  project               = var.project_id
  region                = var.region
  billing_project       = var.project_id
  user_project_override = true
}
