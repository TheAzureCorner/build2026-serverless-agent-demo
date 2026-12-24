variable "environment" {
  type        = string
  description = "Short environment name used in resource names, for example demo or dev."
  default     = "demo"
  validation {
    condition     = can(regex("^[a-z]{2,6}$", var.environment))
    error_message = "Use 2 to 6 lowercase letters so every resource name stays within Azure's length limits."
  }
}

variable "github_owner" {
  type        = string
  description = "GitHub user or organisation that owns the repository the agent dispatches the JIT workflow to."
}

variable "github_repo" {
  type        = string
  description = "Name of the repository that holds .github/workflows/jit-access.yml."
  default     = "build2026-serverless-agent-demo"
}

variable "live_github_dispatch" {
  type        = bool
  description = "Set to true once the GitHub token is in Key Vault. While false, the agent only simulates the workflow dispatch."
  default     = false
}

variable "location" {
  type        = string
  description = "Azure region for every resource in the lab."
  default     = "uksouth"
}

variable "max_jit_hours" {
  type        = number
  description = "Longest access window, in hours, the agent may approve. The agent.md file reads this as $MAX_JIT_HOURS."
  default     = 2
  validation {
    condition     = var.max_jit_hours >= 1 && var.max_jit_hours <= 8
    error_message = "Keep the access window between 1 and 8 hours - just-in-time access should be short."
  }
}

variable "model_capacity" {
  type        = number
  description = "Model throughput in thousands of tokens per minute. 10 is plenty for a live demo."
  default     = 10
  validation {
    condition     = var.model_capacity >= 1 && var.model_capacity <= 100
    error_message = "Choose between 1 and 100 (thousand tokens per minute)."
  }
}

variable "operator_object_id" {
  type        = string
  description = "Microsoft Entra object ID of the person who stores the GitHub token in Key Vault. scripts/bootstrap.ps1 sets this for you."
  validation {
    condition     = can(regex("^[0-9a-fA-F-]{36}$", var.operator_object_id))
    error_message = "This must be an object ID (a GUID). Find yours with: az ad signed-in-user show --query id -o tsv"
  }
}

variable "workload" {
  type        = string
  description = "Short name for what you are building. Used in every resource name."
  default     = "jitagent"
  validation {
    condition     = can(regex("^[a-z0-9]{3,10}$", var.workload))
    error_message = "Use 3 to 10 lowercase letters or numbers so the storage account name fits in 24 characters."
  }
}
