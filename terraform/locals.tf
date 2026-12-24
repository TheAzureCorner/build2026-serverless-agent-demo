locals {
  name_suffix = "${var.workload}-${var.environment}"

  # The agent.md file reads these at runtime, so changing the policy is a config change, not a code change.
  agent_settings = {
    ALLOWED_RESOURCE_PREFIXES = "/subscriptions/"
    MAX_JIT_HOURS             = tostring(var.max_jit_hours)
  }

  github_settings = {
    GITHUB_OWNER       = var.github_owner
    GITHUB_REF         = "main"
    GITHUB_REPO        = var.github_repo
    GITHUB_TOKEN       = "@Microsoft.KeyVault(VaultName=${azurerm_key_vault.main.name};SecretName=${local.github_token_secret_name})"
    GITHUB_WORKFLOW_ID = "jit-access.yml"
    LOCAL_MOCK_GITHUB  = var.live_github_dispatch ? "false" : "true"
  }

  github_token_secret_name = "github-token"

  tags = {
    environment = var.environment
    managed_by  = "terraform"
    workload    = var.workload
  }
}
