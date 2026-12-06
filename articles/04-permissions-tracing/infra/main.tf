# One service account per agent, each holding only the roles that agent needs (REQ-CLD-02).
# The APIs are enabled by the shared infra/terraform; this folder does not touch them.
#
# roles/aiplatform.user bundles aiplatform.endpoints.predict (call Gemini) and
# aiplatform.reasoningEngines.query (invoke another Agent Runtime). Giving it to a
# specialist would let it invoke other agents, so the two are split into custom roles.

locals {
  agents = {
    orchestrator = "Entry agent. Calls the specialists and the model."
    policy       = "Specialist: expense policy search."
    status       = "Specialist: application status lookup."
  }

  # Custom roles. Permission names are taken from `gcloud iam roles describe roles/aiplatform.user`.
  # Sessions/Memory permissions are a first guess; T-22 finds the real minimum by removing them.
  custom_roles = {
    model_caller = {
      title       = "Lab A04 model caller"
      permissions = ["aiplatform.endpoints.predict"]
    }
    agent_invoker = {
      title       = "Lab A04 agent invoker"
      permissions = ["aiplatform.reasoningEngines.get", "aiplatform.reasoningEngines.query"]
    }
    # Found by measurement (T-23b): the managed runtime's telemetry setup calls Resource Manager
    # get_project, which cloudtrace.agent does not cover.
    project_reader = {
      title       = "Lab A04 project reader for telemetry"
      permissions = ["resourcemanager.projects.get"]
    }
    state_user = {
      title = "Lab A04 session and memory user"
      permissions = [
        "aiplatform.sessions.create", "aiplatform.sessions.get", "aiplatform.sessions.list",
        "aiplatform.sessions.run", "aiplatform.sessions.update",
        "aiplatform.memories.generate", "aiplatform.memories.retrieve",
      ]
    }
  }

  # Role key => role id. Predefined roles are used as they are.
  role_ids = merge(
    { for k, r in google_project_iam_custom_role.this : k => r.name },
    {
      usage_consumer = "roles/serviceusage.serviceUsageConsumer"
      log_writer     = "roles/logging.logWriter"
      metric_writer  = "roles/monitoring.metricWriter"
      trace_agent    = "roles/cloudtrace.agent"
      trace_writer   = "roles/telemetry.tracesWriter" # Telemetry API (OTLP), found by measurement
    },
  )

  common_roles = ["usage_consumer", "log_writer", "metric_writer", "trace_agent", "trace_writer", "model_caller", "project_reader"]

  agent_roles = {
    orchestrator = concat(local.common_roles, ["agent_invoker", "state_user"])
    policy       = local.common_roles
    status       = local.common_roles
  }

  bindings = {
    for pair in flatten([
      for agent, keys in local.agent_roles : [
        for key in keys : { agent = agent, key = key }
        if !contains(lookup(var.withheld_roles, agent, []), key)
      ]
    ]) : "${pair.agent}/${pair.key}" => pair
  }
}

resource "google_service_account" "agent" {
  for_each = local.agents

  project      = var.project_id
  account_id   = "${var.name_prefix}-${each.key}"
  display_name = "Lab A04 ${each.key} agent"
  description  = each.value
}

resource "google_project_iam_custom_role" "this" {
  for_each = local.custom_roles

  project     = var.project_id
  role_id     = replace("${var.name_prefix}_${each.key}", "-", "_")
  title       = each.value.title
  permissions = each.value.permissions
}

resource "google_project_iam_member" "agent" {
  for_each = local.bindings

  project = var.project_id
  role    = local.role_ids[each.value.key]
  member  = google_service_account.agent[each.value.agent].member
}

# Deploying an agent "as" its SA requires iam.serviceAccountUser on that SA.
resource "google_service_account_iam_member" "deployer" {
  for_each = {
    for pair in setproduct(keys(local.agents), var.deployer_members) : "${pair[0]}/${pair[1]}" => pair
  }

  service_account_id = google_service_account.agent[each.value[0]].name
  role               = "roles/iam.serviceAccountUser"
  member             = each.value[1]
}

# Calling a specialist as the orchestrator SA from a workstation, to see the IAM failure
# without running the orchestrator in the cloud.
resource "google_service_account_iam_member" "impersonator" {
  for_each = toset(var.impersonators)

  service_account_id = google_service_account.agent["orchestrator"].name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = each.value
}

# Staging bucket for the managed A2aAgent deploys (article 2's deploy.cli uploads the pickled
# agent and the `expense` package here). Deleted together with everything else.
resource "random_id" "bucket" {
  byte_length = 3
}

resource "google_storage_bucket" "staging" {
  project                     = var.project_id
  name                        = "${var.name_prefix}-staging-${random_id.bucket.hex}"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = true
  labels                      = { lab-article = "04", lab-purpose = "a2a-runtime-staging" }
}
