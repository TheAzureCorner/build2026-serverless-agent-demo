terraform {
  required_version = "~> 1.17"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }
}

# Credentials and subscription come from ARM_* environment variables (OIDC in CI, Azure CLI locally).
provider "azurerm" {
  features {}

  # Storage keys are disabled, so Terraform talks to storage with Microsoft Entra ID.
  storage_use_azuread = true
}
