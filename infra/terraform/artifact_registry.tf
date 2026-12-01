# Optional: only for `deploy --mode image` (pre-built image). The default deployment uploads the
# Dockerfile + source to Agent Runtime and needs no registry in this project.
resource "google_artifact_registry_repository" "agents" {
  count = var.enable_artifact_registry ? 1 : 0

  project       = var.project_id
  location      = var.region
  repository_id = "agents"
  format        = "DOCKER"
  description   = "Agent container images"
  labels        = local.labels

  cleanup_policy_dry_run = false

  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = var.artifact_registry_keep_count
    }
  }

  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      older_than = "604800s" # 7 days
    }
  }

  depends_on = [google_project_service.services]
}

# Agent Platform service agents pull the image when deploying with container_spec.
# The gcp-sa-aiplatform-re agent is created by Google on first Agent Runtime use; if apply fails
# because it does not exist yet, deploy once (source mode) and re-apply.
resource "google_artifact_registry_repository_iam_member" "service_agent_reader" {
  for_each = var.enable_artifact_registry ? toset([
    "serviceAccount:service-${data.google_project.this.number}@gcp-sa-aiplatform.iam.gserviceaccount.com",
    "serviceAccount:service-${data.google_project.this.number}@gcp-sa-aiplatform-re.iam.gserviceaccount.com",
  ]) : toset([])

  project    = var.project_id
  location   = var.region
  repository = google_artifact_registry_repository.agents[0].name
  role       = "roles/artifactregistry.reader"
  member     = each.value

  depends_on = [google_project_service_identity.aiplatform]
}
