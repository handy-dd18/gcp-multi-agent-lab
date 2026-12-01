# Dedicated, least-privilege identity for the agent (instead of the default compute SA).
resource "google_service_account" "runtime" {
  project      = var.project_id
  account_id   = var.runtime_service_account_id
  display_name = "Sample agent runtime (${var.env_name})"
  description  = "Identity of the ADK agent running on Agent Runtime."

  depends_on = [google_project_service.services]
}

locals {
  runtime_roles = [
    "roles/aiplatform.user", # Gemini, Sessions, Memory Bank
    "roles/serviceusage.serviceUsageConsumer",
    "roles/logging.logWriter",
    "roles/monitoring.metricWriter",
    "roles/cloudtrace.agent",
  ]
}

resource "google_project_iam_member" "runtime" {
  for_each = toset(local.runtime_roles)

  project = var.project_id
  role    = each.value
  member  = google_service_account.runtime.member
}

# Deployers must be able to attach the runtime SA to the Agent Runtime resource.
resource "google_service_account_iam_member" "deployer_act_as" {
  for_each = toset(var.deployer_members)

  service_account_id = google_service_account.runtime.name
  role               = "roles/iam.serviceAccountUser"
  member             = each.value
}
