plugin "terraform" {
  enabled = true
  preset  = "recommended"
}

plugin "azurerm" {
  enabled = true
  version = "0.33.0"
  source  = "github.com/terraform-linters/tflint-ruleset-azurerm"
}

# The lab is destroyed at the end of every session, so prevent_destroy would get in the way.
rule "azurerm_resources_missing_prevent_destroy" {
  enabled = false
}
