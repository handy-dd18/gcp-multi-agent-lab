locals {
  labels = {
    app = "sample-agent"
    env = var.env_name
  }

  base_services = [
    "aiplatform.googleapis.com",
    "iam.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com",
    "cloudtrace.googleapis.com",
    # Enabling an API is free. Cloud Build may be used when Agent Runtime builds the
    # image from the uploaded Dockerfile (image_spec); keep it until verified otherwise.
    "cloudbuild.googleapis.com",
  ]

  optional_services = concat(
    var.enable_artifact_registry ? ["artifactregistry.googleapis.com"] : [],
    var.enable_mcp_secret ? ["secretmanager.googleapis.com"] : [],
    var.billing_account_id != "" ? ["billingbudgets.googleapis.com"] : [],
  )
}

data "google_project" "this" {
  project_id = var.project_id
}

resource "google_project_service" "services" {
  for_each = toset(concat(local.base_services, local.optional_services))

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# Make sure the Agent Platform service agent exists before IAM bindings refer to it.
resource "google_project_service_identity" "aiplatform" {
  provider = google-beta

  project = var.project_id
  service = "aiplatform.googleapis.com"

  depends_on = [google_project_service.services]
}
