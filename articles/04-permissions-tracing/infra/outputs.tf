output "service_accounts" {
  description = "Agent => service account email."
  value       = { for k, v in google_service_account.agent : k => v.email }
}

output "bindings" {
  description = "Agent/role bindings that exist after the last apply."
  value       = sort(keys(local.bindings))
}
