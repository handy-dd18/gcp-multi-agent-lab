# Article 5 only. Destroy right after the measurement: `terraform destroy` in this folder.
# The RAG Engine corpus is managed by scripts, not Terraform (Spanner mode was refused for this project; Serverless mode was used).

resource "google_storage_bucket" "docs" {
  provider = google-beta
  name                        = "${var.project_id}-rag-docs-${var.suffix}"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = true
}

resource "google_discovery_engine_data_store" "policy" {
  provider = google-beta
  location                    = "global"
  data_store_id               = "policy-docs-${var.suffix}"
  display_name                = "policy-docs-${var.suffix}"
  industry_vertical           = "GENERIC"
  content_config              = "CONTENT_REQUIRED"
  solution_types              = ["SOLUTION_TYPE_SEARCH"]
  create_advanced_site_search = false
}
