# Agent Engines without code, used only as Memory Banks, to compare similarity search by
# embedding model. Nothing runs on them, so there is no compute to bill.
# The APIs are enabled by the shared infra/terraform.

locals {
  # null keeps the default model (text-embedding-005).
  embedding_models = {
    default      = null
    multilingual = "text-multilingual-embedding-002"
  }
}

resource "google_vertex_ai_reasoning_engine" "memory_bank" {
  provider = google-beta
  for_each = local.embedding_models

  display_name    = "lab-a01-memory-${each.key}"
  region          = var.region
  deletion_policy = "FORCE" # delete the memories together with the engine

  context_spec {
    memory_bank_config {
      dynamic "similarity_search_config" {
        for_each = each.value == null ? [] : [each.value]
        content {
          embedding_model = "projects/${var.project_id}/locations/${var.region}/publishers/google/models/${similarity_search_config.value}"
        }
      }
    }
  }
}
