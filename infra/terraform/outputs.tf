output "runtime_service_account_email" {
  description = "Set as RUNTIME_SERVICE_ACCOUNT in agents/<agent>/.env."
  value       = google_service_account.runtime.email
}

output "artifact_registry_repository" {
  description = "Image repository prefix for `deploy --mode image` (null when disabled)."
  value = var.enable_artifact_registry ? (
    "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.agents[0].repository_id}"
  ) : null
}

output "mcp_servers_secret" {
  description = "Set as MCP_SERVERS_SECRET in agents/<agent>/.env (null when disabled)."
  value       = var.enable_mcp_secret ? google_secret_manager_secret.mcp_servers[0].secret_id : null
}
