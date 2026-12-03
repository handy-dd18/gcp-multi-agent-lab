output "memory_banks" {
  description = "Resource names by embedding model."
  value       = { for k, v in google_vertex_ai_reasoning_engine.memory_bank : k => v.id }
}
