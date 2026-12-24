output "agent_chat_ui_url" {
  type        = string
  description = "Built-in chat page for the agent. It asks for a function key the first time you open it."
  value       = "https://${azurerm_function_app_flex_consumption.main.default_hostname}/api/agents/jit_admin/"
}

output "function_app_name" {
  type        = string
  description = "Name of the Function App that hosts the agent. The pipeline deploys src/ here."
  value       = azurerm_function_app_flex_consumption.main.name
}

output "jit_access_url" {
  type        = string
  description = "HTTP trigger defined in jit-admin.agent.md. Needs a function key in the x-functions-key header."
  value       = "https://${azurerm_function_app_flex_consumption.main.default_hostname}/api/agent/jit-access"
}

output "key_vault_name" {
  type        = string
  description = "Key Vault that holds the GitHub token the agent uses to dispatch the workflow."
  value       = azurerm_key_vault.main.name
}

output "openai_endpoint" {
  type        = string
  description = "Azure OpenAI endpoint the agent uses. Keys are disabled - only Entra ID sign-ins work."
  value       = azurerm_cognitive_account.openai.endpoint
}

output "resource_group_name" {
  type        = string
  description = "Resource group that holds everything in the lab."
  value       = azurerm_resource_group.main.name
}

output "resource_group_portal_url" {
  type        = string
  description = "Open the lab's resource group in the Azure portal."
  value       = "https://portal.azure.com/#resource${azurerm_resource_group.main.id}"
}
