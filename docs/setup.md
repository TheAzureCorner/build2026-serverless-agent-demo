# ⚙️ Setup

The lab needs a few things in place before you start. One script does all of it, so you can get straight to the fun part: **an agent defined in markdown, running on Azure Functions**.

---

## ✅ Before you start

- You're **Owner** on an Azure subscription (the script creates role assignments).
- You've forked the repo and cloned your fork.
- You have **PowerShell 7**, **Azure CLI**, **GitHub CLI** and **Git** - or you're using [Azure Cloud Shell](https://shell.azure.com) in PowerShell mode, where they're all pre-installed.
- You're signed in to Azure as a **user**, not a service principal - the script records your object ID so you can store the GitHub token later.

---

## ▶️ Run it

From the root of your clone:

```powershell
az login          # sign in to Azure
gh auth login     # sign in to GitHub
./scripts/bootstrap.ps1
```

The script shows you the subscription and repo it's about to use and asks before it changes anything.

> [!TIP]
> Re-running the script is safe. Anything that already exists is reused, so if something fails part-way, just fix it and run it again.

### 🎛️ Options

| Option | What it does |
| --- | --- |
| `-Location westeurope` | Put the state storage and pipeline identity in a different region (default `uksouth`). The lab itself uses the `location` Terraform variable |
| `-GitHubRepo owner/name` | Set the repo if it can't be worked out from `git remote` |
| `-Force` | Skip the "are you sure?" prompt |
| `-Remove` | Delete everything the script created |

---

## 🔍 What just happened?

<details>
<summary><b>Click to see everything the script set up, and why</b></summary>

| Created | Why |
| --- | --- |
| Resource providers registered: Storage, ManagedIdentity, Web, CognitiveServices, KeyVault, Insights, OperationalInsights | The azurerm v5 provider no longer registers them for you |
| Resource group `rg-tfstate-serverlessagent` with storage account `stagenttf<12 characters>` and a `tfstate` container | Terraform's **state** - its memory of what it built |
| Storage hardening: no public access, HTTPS only, **storage keys disabled**, versioning, soft delete, delete lock | Only Microsoft Entra ID sign-ins can read the state, and mistakes can be rolled back |
| Managed identity `id-serverlessagent-github` | The "user" GitHub Actions signs in to Azure as |
| 3 federated credentials: `pull_request`, `ref:refs/heads/main`, `environment:production` | **OIDC**: Azure trusts short-lived tokens from *your repo only*. No passwords or client secrets anywhere |
| **Contributor** on the subscription, **Storage Blob Data Contributor** on the state container | Lets the pipeline create the lab resources and read/write state |
| 🆕 **Role Based Access Control Administrator** on the subscription, with a condition | Terraform gives the Function App its own permissions. The condition means the pipeline can only assign the seven roles the lab uses - never Owner or Contributor |
| `storage_account_name` set in `terraform/backend.tf` | Points Terraform at your state |
| GitHub variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` | Tell the pipeline which identity, tenant and subscription to use. These are IDs, not secrets |
| 🆕 GitHub variable `OPERATOR_OBJECT_ID` | Your Entra object ID. Terraform makes you **Key Vault Secrets Officer** on the lab's vault so you can store the GitHub token yourself |
| GitHub environment `production` | The **approval gate** - nothing deploys until you say so |

Want to read the commands? [scripts/bootstrap.ps1](../scripts/bootstrap.ps1) has a comment on every block.

</details>

---

## 🙋 No GitHub CLI?

The script still sets up Azure and prints the values you need. Add them in your repo:

1. **Settings → Secrets and variables → Actions → Variables**: add `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` and `OPERATOR_OBJECT_ID`.
2. **Settings → Environments → New environment** `production`: tick **Required reviewers** and add yourself. Under **Deployment branches and tags**, choose **Selected branches** and add `main`.

---

## 🧹 Clean up

When you've finished the lab:

1. Run the pipeline with **Destroy all lab resources** ticked and approve it.
2. Then remove the setup:

```powershell
./scripts/bootstrap.ps1 -Remove
```

> [!WARNING]
> Do step 1 first. `-Remove` deletes the state, so Terraform would no longer know about anything still running.

---

## 🆘 Troubleshooting

| Problem | Fix |
| --- | --- |
| `You are not signed in to Azure` | Run `az login` (in Cloud Shell you already are) |
| `Couldn't read your Microsoft Entra object ID` | Sign in as yourself with `az login`, not with a service principal |
| `AuthorizationFailed` while granting access | You need **Owner** (or User Access Administrator) on the subscription |
| `Could not add you as a reviewer` | Private repos need GitHub Pro/Team for environment approvals - make your fork public |
| `AADSTS700213` in the pipeline | The repo name changed since setup - re-run the script |
| Pipeline `AuthorizationFailed` right after setup | Azure permissions can take a few minutes - re-run the job |
| Script blocked on Windows | Run `Unblock-File ./scripts/bootstrap.ps1`, or use `pwsh -ExecutionPolicy Bypass -File ./scripts/bootstrap.ps1` |

---

All set? Head back to the [readme](../README.md) and read the agent in step 1.
