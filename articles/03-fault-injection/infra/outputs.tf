output "runtime_service_account_email" {
  description = "Set as RUNTIME_SERVICE_ACCOUNT when deploying the specialist."
  value       = google_service_account.runtime.email
}

output "caller_service_account_email" {
  description = "The identity to call the deployed specialist as (impersonate it)."
  value       = google_service_account.caller.email
}

output "custom_role_id" {
  value = google_project_iam_custom_role.invoker.id
}
