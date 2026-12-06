# Temporary PostgreSQL-compatible database for the A2A task store comparison (T-24).
# Every resource carries the labels that `make tmp-check` looks for.
locals {
  labels = {
    lab-temporary = "true"
    lab-purpose   = "a2a-task-store"
    lab-created   = formatdate("YYYYMMDD", timestamp())
  }
}

resource "google_sql_database_instance" "task_store" {
  name                = "${var.name_prefix}-tasks"
  database_version    = "POSTGRES_16"
  region              = var.region
  deletion_protection = false

  settings {
    tier            = var.tier
    edition         = "ENTERPRISE"
    user_labels     = local.labels
    disk_size       = 10
    disk_autoresize = false
    backup_configuration {
      enabled = false
    }
  }

  lifecycle {
    ignore_changes = [settings[0].user_labels["lab-created"]]
  }
}

resource "google_sql_database" "tasks" {
  name     = "tasks"
  instance = google_sql_database_instance.task_store.name
}

output "instance_connection_name" {
  value = google_sql_database_instance.task_store.connection_name
}
