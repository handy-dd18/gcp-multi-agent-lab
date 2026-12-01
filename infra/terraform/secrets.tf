# Optional: holds MCP_SERVERS_JSON (MCP endpoints and their auth headers).
# Terraform creates only the secret container; add versions out of band so that
# credentials never land in Terraform state:
#   gcloud secrets versions add mcp-servers --data-file=mcp_servers.json
resource "google_secret_manager_secret" "mcp_servers" {
  count = var.enable_mcp_secret ? 1 : 0

  project   = var.project_id
  secret_id = "mcp-servers"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.services]
}

# Agent Runtime resolves secret env vars with the Agent Platform service agent.
resource "google_secret_manager_secret_iam_member" "mcp_servers_service_agent" {
  count = var.enable_mcp_secret ? 1 : 0

  project   = var.project_id
  secret_id = google_secret_manager_secret.mcp_servers[0].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_project_service_identity.aiplatform.member
}
