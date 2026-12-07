# Resources for article 6 only. IAM is additive (*_iam_member), APIs are enabled outside.

variable "project_id" {
  type        = string
  description = "Pass with TF_VAR_project_id. Never commit it."
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "prefix" {
  type    = string
  default = "lab-a06"
}

resource "google_service_account" "sa" {
  for_each     = toset(["runtime", "relay", "build"])
  account_id   = "${var.prefix}-${each.key}"
  display_name = "Article 6 ${each.key}"
}

locals {
  project_roles = {
    runtime_ai    = ["runtime", "roles/aiplatform.user"]
    # aiplatform.user has no sessions.get and no memories.*: the agent needs these too.
    runtime_sess  = ["runtime", "roles/aiplatform.sessionUser"]
    runtime_mem   = ["runtime", "roles/aiplatform.memoryUser"]
    relay_ai      = ["relay", "roles/aiplatform.user"]
    relay_fs      = ["relay", "roles/datastore.viewer"]
    build_logging = ["build", "roles/logging.logWriter"]
  }
}

resource "google_project_iam_member" "role" {
  for_each = local.project_roles
  project  = var.project_id
  role     = each.value[1]
  member   = google_service_account.sa[each.value[0]].member
}

resource "random_id" "bucket" {
  byte_length = 3
}

resource "google_storage_bucket" "staging" {
  name                        = "${var.prefix}-staging-${random_id.bucket.hex}"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = true
  labels                      = { lab-article = "06" }
}

resource "google_storage_bucket_iam_member" "build_reads_source" {
  bucket = google_storage_bucket.staging.name
  role   = "roles/storage.objectViewer"
  member = google_service_account.sa["build"].member
}

resource "google_artifact_registry_repository" "images" {
  repository_id = "${var.prefix}-images"
  location      = var.region
  format        = "DOCKER"
  labels        = { lab-article = "06" }
}

resource "google_artifact_registry_repository_iam_member" "build_pushes" {
  repository = google_artifact_registry_repository.images.name
  location   = var.region
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.sa["build"].member
}

resource "google_firestore_database" "directory" {
  name                    = "${var.prefix}-db"
  location_id             = var.region
  type                    = "FIRESTORE_NATIVE"
  delete_protection_state = "DELETE_PROTECTION_DISABLED"
  deletion_policy         = "DELETE"
}

output "staging_bucket" {
  value = google_storage_bucket.staging.name
}
