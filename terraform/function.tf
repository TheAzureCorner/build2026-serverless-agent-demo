resource "azurerm_user_assigned_identity" "app" {
  name                = "id-${local.name_suffix}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags
}

resource "azurerm_storage_account" "app" {
  name                            = "st${var.workload}${random_string.suffix.result}"
  location                        = azurerm_resource_group.main.location
  resource_group_name             = azurerm_resource_group.main.name
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  shared_access_key_enabled       = false # identity-only access, no connection strings
  default_to_oauth_authentication = true
  tags                            = local.tags
}

resource "azurerm_storage_container" "package" {
  name                  = "app-package"
  storage_account_id    = azurerm_storage_account.app.id
  container_access_type = "private"
}

# Blob for deployment packages and agent chat history, queues and tables for the Functions host.
resource "azurerm_role_assignment" "app_storage" {
  for_each = toset([
    "Storage Blob Data Owner",
    "Storage Queue Data Contributor",
    "Storage Table Data Contributor",
  ])

  scope                = azurerm_storage_account.app.id
  role_definition_name = each.value
  principal_id         = azurerm_user_assigned_identity.app.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_service_plan" "main" {
  name                = "asp-${local.name_suffix}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  os_type             = "Linux"
  sku_name            = "FC1" # Flex Consumption: scales to zero, pay per execution
  tags                = local.tags
}

resource "azurerm_function_app_flex_consumption" "main" {
  name                                           = "func-${local.name_suffix}-${random_string.suffix.result}"
  location                                       = azurerm_resource_group.main.location
  resource_group_name                            = azurerm_resource_group.main.name
  service_plan_id                                = azurerm_service_plan.main.id
  storage_container_type                         = "blobContainer"
  storage_container_endpoint                     = "${azurerm_storage_account.app.primary_blob_endpoint}${azurerm_storage_container.package.name}"
  storage_authentication_type                    = "UserAssignedIdentity"
  storage_user_assigned_identity_id              = azurerm_user_assigned_identity.app.id
  runtime_name                                   = "python"
  runtime_version                                = "3.13" # the agents runtime needs Python 3.13 or later
  instance_memory_in_mb                          = 2048
  maximum_instance_count                         = 40
  https_only                                     = true
  webdeploy_publish_basic_authentication_enabled = false
  tags                                           = local.tags

  identity {
    type         = "SystemAssigned, UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.app.id]
  }

  site_config {
    application_insights_connection_string = azurerm_application_insights.main.connection_string
    minimum_tls_version                    = "1.2"
  }

  app_settings = merge(local.agent_settings, local.github_settings, {
    APPLICATIONINSIGHTS_AUTHENTICATION_STRING = "ClientId=${azurerm_user_assigned_identity.app.client_id};Authorization=AAD"
    AZURE_CLIENT_ID                           = azurerm_user_assigned_identity.app.client_id
    AZURE_FUNCTIONS_AGENTS_PROVIDER           = "azure_openai"
    AZURE_OPENAI_DEPLOYMENT                   = azurerm_cognitive_deployment.model.name
    AZURE_OPENAI_ENDPOINT                     = azurerm_cognitive_account.openai.endpoint
    AzureWebJobsStorage__blobServiceUri       = azurerm_storage_account.app.primary_blob_endpoint
    AzureWebJobsStorage__clientId             = azurerm_user_assigned_identity.app.client_id
    AzureWebJobsStorage__credential           = "managedidentity"
    AzureWebJobsStorage__queueServiceUri      = azurerm_storage_account.app.primary_queue_endpoint
    AzureWebJobsStorage__tableServiceUri      = azurerm_storage_account.app.primary_table_endpoint
  })

  # The app must be able to read storage before it starts.
  depends_on = [azurerm_role_assignment.app_storage]
}
