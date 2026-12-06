# Resources for the auth_denied measurement of article 3. Create: terraform apply. Delete: terraform destroy.
# Run both inside this folder. Nothing here is shared with infra/terraform or with other articles.

locals {
  # Only the permissions needed to call a deployed Agent Runtime resource.
  caller_permissions = [
    "aiplatform.reasoningEngines.get",
    "aiplatform.reasoningEngines.query",
    "aiplatform.reasoningEngineRuntimeRevisions.get",
    "aiplatform.reasoningEngineRuntimeRevisions.query",
  ]

  # The same set as the base setup (infra/terraform): the identity the agent runs as.
  runtime_roles = [
    "roles/aiplatform.user",
    "roles/serviceusage.serviceUsageConsumer",
    "roles/logging.logWriter",
  ]
}

# The enabled APIs are shared with the project. Destroying here leaves them enabled.
resource "google_project_service" "services" {
  for_each = toset(["aiplatform.googleapis.com", "iam.googleapis.com", "cloudbuild.googleapis.com"])

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# The identity the deployed specialist runs as.
resource "google_service_account" "runtime" {
  project      = var.project_id
  account_id   = "${var.name_prefix}-runtime"
  display_name = "Article 3 fault experiment: specialist runtime"

  depends_on = [google_project_service.services]
}

resource "google_project_iam_member" "runtime" {
  for_each = toset(local.runtime_roles)

  project = var.project_id
  role    = each.value
  member  = google_service_account.runtime.member
}

resource "google_service_account_iam_member" "deployer_act_as" {
  for_each = toset(var.deployer_members)

  service_account_id = google_service_account.runtime.name
  role               = "roles/iam.serviceAccountUser"
  member             = each.value
}

# The identity of the caller (the orchestrator side). Its role is what auth_denied removes.
resource "google_service_account" "caller" {
  project      = var.project_id
  account_id   = "${var.name_prefix}-caller"
  display_name = "Article 3 fault experiment: caller"

  depends_on = [google_project_service.services]
}

resource "google_service_account_iam_member" "caller_impersonation" {
  for_each = toset(var.caller_impersonators)

  service_account_id = google_service_account.caller.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = each.value
}

resource "google_project_iam_custom_role" "invoker" {
  project     = var.project_id
  role_id     = "${replace(var.name_prefix, "-", "")}Invoker${var.custom_role_suffix}"
  title       = "Article 3 fault experiment: specialist invoker"
  description = "Calls an Agent Runtime resource. Nothing else."
  permissions = local.caller_permissions

  depends_on = [google_project_service.services]
}

# auth_denied: count = 0 removes this binding. The caller then loses the permission to call.
resource "google_project_iam_member" "caller_invoker" {
  count = var.grant_caller_role ? 1 : 0

  project = var.project_id
  role    = google_project_iam_custom_role.invoker.id
  member  = google_service_account.caller.member
}
