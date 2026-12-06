# T-47: service account and additive IAM for the event-driven ingestion. Article 5 only.
# Only google_project_iam_member is used (no iam_policy / iam_binding), so other articles' grants stay untouched.

data "google_project" "this" {
  provider = google-beta
}

resource "google_service_account" "ingest" {
  provider     = google-beta
  account_id   = "rag-ingest-${var.suffix}"
  display_name = "rag-ingest-${var.suffix}"
}

resource "google_project_iam_member" "ingest" {
  provider = google-beta
  for_each = toset([
    "roles/aiplatform.user",
    "roles/eventarc.eventReceiver",
    "roles/run.invoker",
    "roles/logging.logWriter",
    "roles/artifactregistry.writer",
    "roles/storage.objectViewer",
    "roles/cloudbuild.builds.builder",
  ])
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.ingest.email}"
}

# Cloud Storage publishes the events through its service agent.
resource "google_project_iam_member" "gcs_publisher" {
  provider = google-beta
  project  = var.project_id
  role     = "roles/pubsub.publisher"
  member   = "serviceAccount:service-${data.google_project.this.number}@gs-project-accounts.iam.gserviceaccount.com"
}
