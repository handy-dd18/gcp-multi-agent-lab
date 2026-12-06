# Resources for article 2 only (T-19, T-21). IAM is additive: *_iam_member, never
# iam_policy / iam_binding, so other articles' grants are never replaced.

resource "google_service_account" "runtime" {
  account_id   = "${var.prefix}-runtime"
  display_name = "Article 2 Agent Runtime identity"
}

resource "google_project_iam_member" "runtime_aiplatform_user" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = google_service_account.runtime.member
}

# The deployer may attach this service account to a runtime (this SA only).
resource "google_service_account_iam_member" "deployer_act_as" {
  service_account_id = google_service_account.runtime.name
  role               = "roles/iam.serviceAccountUser"
  member             = var.deployer_member
}

resource "random_id" "bucket" {
  byte_length = 3
}

resource "google_storage_bucket" "staging" {
  name                        = "${var.prefix}-staging-${random_id.bucket.hex}"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = true
  labels                      = { lab-article = "02", lab-purpose = "a2a-runtime-staging" }
}

output "service_account_email" {
  value = google_service_account.runtime.email
}

output "staging_bucket" {
  value = google_storage_bucket.staging.name
}
