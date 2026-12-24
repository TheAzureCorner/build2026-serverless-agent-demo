# 🔬 Pipeline deep dive

This guide walks through [.github/workflows/deploy.yml](../.github/workflows/deploy.yml) block by block. Open them side by side.

> [!TIP]
> Done [lab-terraform-myfirstpipeline](https://github.com/TheAzureCorner/lab-terraform-myfirstpipeline)? Look out for the 🆕 markers - they're what this lab adds.

---

## 🗺️ The big picture

| | CI - Check & Plan | CD - Deploy |
| --- | --- | --- |
| **Runs on** | Every pull request and every push to `main` | `main` only, after CI passes |
| **Waits for approval?** | No | Yes |
| **Changes Azure?** | Never | Yes - infrastructure first, then the agent's code |

How GitHub signs in to Azure without a password:

```mermaid
sequenceDiagram
    autonumber
    participant GH as GitHub Actions
    participant Entra as Microsoft Entra ID
    participant Azure

    GH->>Entra: Signed token for repo X, branch main
    Entra->>Entra: Matches a federated credential?
    Entra-->>GH: Short-lived Azure access token
    GH->>Azure: terraform apply, then deploy the agent
```

No password or client secret exists anywhere. The token lasts minutes, and only works from the places you trusted in [setup](setup.md).

---

## 1️⃣ Triggers - when does it run?

```yaml
on:
  pull_request:
    branches: [main]
    paths: ["terraform/**", "src/**", ".github/workflows/deploy.yml"]
  push:
    branches: [main]
    paths: ["terraform/**", "src/**", ".github/workflows/deploy.yml"]
  workflow_dispatch:
    inputs:
      destroy:
        description: "💣 Destroy all lab resources"
        type: boolean
        default: false
```

| Trigger | When | What happens |
| --- | --- | --- |
| `pull_request` | A PR into `main` is opened or updated | CI only - shows the plan for review |
| `push` | A commit lands on `main` (usually a merge) | CI, then CD after approval |
| `workflow_dispatch` | You click **Run workflow** | Same as a push. Tick destroy to tear everything down |

🆕 `src/**` is in `paths`, so editing the agent's markdown runs the pipeline too. Changes to `before/` or `docs/` don't.

---

## 2️⃣ Permissions - least privilege

```yaml
permissions:
  contents: read # read the code
  id-token: write # sign in to Azure with OIDC
```

Listing permissions turns everything else **off**. `id-token: write` doesn't let the job write to your repo - it only lets it ask for a sign-in token.

---

## 3️⃣ Shared settings

```yaml
env:
  TF_VERSION: "1.17.3"
  TF_INPUT: false
  ARM_USE_OIDC: true
  ARM_CLIENT_ID: ${{ vars.AZURE_CLIENT_ID }}
  ARM_TENANT_ID: ${{ vars.AZURE_TENANT_ID }}
  ARM_SUBSCRIPTION_ID: ${{ vars.AZURE_SUBSCRIPTION_ID }}
  TF_VAR_github_owner: ${{ github.repository_owner }}
  TF_VAR_github_repo: ${{ github.event.repository.name }}
  TF_VAR_live_github_dispatch: ${{ vars.LIVE_GITHUB_DISPATCH || 'false' }}
  TF_VAR_operator_object_id: ${{ vars.OPERATOR_OBJECT_ID }}
```

| Setting | Why |
| --- | --- |
| `TF_VERSION` | Everyone - you, CI, CD - runs exactly the same Terraform |
| `TF_INPUT: false` | Terraform fails instead of waiting for keyboard input that will never come |
| `ARM_USE_OIDC` + `ARM_*` | Tells the azurerm provider and backend to sign in with the OIDC token. These are IDs, so they're **variables**, not secrets |
| 🆕 `TF_VAR_github_owner` / `TF_VAR_github_repo` | Any `TF_VAR_<name>` fills in a Terraform variable. These come from GitHub itself, so your fork points the agent at your fork |
| 🆕 `TF_VAR_live_github_dispatch` | Off until you store the token and set `LIVE_GITHUB_DISPATCH`. `\|\| 'false'` is the default when the variable doesn't exist |
| 🆕 `TF_VAR_operator_object_id` | You, so Terraform can let you store the GitHub token in Key Vault |

---

## 4️⃣ CI - Check & Plan

| Step | Command | Why |
| --- | --- | --- |
| 📥 Checkout | `actions/checkout` | Get the code |
| 🔧 Set up Terraform | `hashicorp/setup-terraform` | Install the pinned version. `terraform_wrapper: false` keeps output clean for scripts |
| 🔧 Set up TFLint | `terraform-linters/setup-tflint` | Install the linter |
| 🎨 Check formatting | `terraform fmt -check -recursive -diff` | Fails on messy formatting and shows the fix |
| 🏗️ Init | `terraform init` | Download providers (checked against `.terraform.lock.hcl`) and connect to state |
| ✅ Validate | `terraform validate` | Catches typos and wrong argument types |
| 🧹 Lint | `tflint --init && tflint` | Catches Azure-specific mistakes `validate` can't, using [.tflint.hcl](../terraform/.tflint.hcl) |
| 📋 Plan | `terraform plan -out=tfplan` | Work out what would change and save it |
| 📝 Show plan in summary | `terraform show` | Puts the plan on the run page so reviewers don't dig through logs |
| 🆕 📦 Save plan | `actions/upload-artifact` | On `main` only, keeps the plan for CD for one day |

### Reading a plan

| Symbol | Meaning |
| --- | --- |
| `+` | Create |
| `~` | Change in place |
| `-/+` | Destroy and recreate - read these carefully |
| `-` | Destroy |

---

## 5️⃣ The approval gate

```yaml
    environment: production # ⏸️ pauses here until a reviewer approves
    concurrency: production # one deployment at a time
```

| Setting | Why |
| --- | --- |
| `environment: production` | The run stops until a required reviewer approves. Only `main` may deploy here (set up by the bootstrap) |
| `concurrency: production` | Two merges in a row queue up instead of fighting over the state lock |

---

## 6️⃣ CD - Deploy

| Step | Command | Why |
| --- | --- | --- |
| 🏗️ Init | `terraform init` | Fresh runner, so connect to state again |
| 🆕 📥 Download plan | `actions/download-artifact` | Fetch the plan CI made |
| 🚀 Apply | `terraform apply tfplan` | Apply **exactly** the plan you approved - nothing else |
| 📊 Show outputs | `terraform output` | URLs and names in the run summary, and the app name for the next step |
| 🆕 🔑 Sign in to Azure | `azure/login` | Same OIDC identity, now for the Azure CLI |
| 🆕 🤖 Deploy the agent | `Azure/functions-action` | Zips `src/` and ships it to the Function App |

### 🆕 Why apply the saved plan?

The plan holds no secrets - the only secret, the GitHub token, lives in Key Vault and Terraform only writes a *reference* to it. So CD can safely reuse CI's plan, and what you reviewed is exactly what runs. If another run changed the state in between, `apply` refuses the stale plan rather than guessing.

### 🆕 Deploying the agent

```yaml
      - name: 🤖 Deploy the agent
        if: ${{ !inputs.destroy }}
        uses: Azure/functions-action@v1
        with:
          app-name: ${{ steps.outputs.outputs.function_app_name }}
          package: src
          remote-build: true
          respect-funcignore: true
```

| Setting | Why |
| --- | --- |
| `package: src` | Only the agent ships. `before/`, `docs/` and `terraform/` stay out |
| `remote-build: true` | Flex Consumption installs `requirements.txt` in Azure, on Linux, with the right Python |
| `respect-funcignore: true` | [src/.funcignore](../src/.funcignore) keeps `local.settings.json` and virtual environments out of the package |

The pipeline identity is **Contributor**, which covers deploying code. No publishing password is involved - basic-auth publishing is switched off on the app.

### What a destroy run looks like

Tick **Destroy all lab resources**: CI plans a destroy (every line `-`), you approve, CD applies it and skips the deploy steps.

---

## 🧠 Terraform ideas you'll meet

| Idea | In one line |
| --- | --- |
| **State** | Terraform's memory of what it built. Stored in Azure and locked during a run |
| **Lock file** | `.terraform.lock.hcl` pins exact provider versions - commit it |
| 🆕 **`merge()`** | [function.tf](../terraform/function.tf) builds app settings from three maps so agent, GitHub and platform settings stay grouped |
| 🆕 **`for_each` over a set** | One `azurerm_role_assignment` block grants three storage roles |
| 🆕 **Key Vault reference** | `@Microsoft.KeyVault(...)` in an app setting - Azure fetches the secret, Terraform never sees it |
| 🆕 **Variable validation** | `max_jit_hours` refuses anything over 8 - a guardrail on the guardrail |

---

## 🏆 Challenges

### 🥉 Bronze

- Change `max_jit_hours` to `4` and watch only one app setting change in the plan. Then ask the agent for 3 hours.
- **Reject** a deployment and check nothing changed in Azure.

### 🥈 Silver

- Add a timer-triggered agent in `src/` - for example `access-review.agent.md` that runs every morning and summarises yesterday's requests. No Python needed.
- Post the plan as a PR comment with `actions/github-script` (the job needs `pull-requests: write`).
- Add an `on: schedule` trigger that plans nightly to spot **drift**.

### 🥇 Gold

- **Verify, don't trust:** add a tool that checks the requester against an Entra ID group before the agent approves.
- Switch the endpoints to `http_auth: entra` and turn on App Service Authentication in Terraform.
- Add [agent evaluations](https://github.com/Azure/azure-functions-agents-runtime/blob/main/docs/evaluation.md) to CI so a guardrail edit that makes the agent approve bad requests fails the pull request.
- **Pin actions to commit SHAs** instead of tags. Dependabot will still keep them up to date.

---

## 📚 Further reading

- [Azure Functions agents runtime](https://github.com/Azure/azure-functions-agents-runtime) and its [front matter spec](https://github.com/Azure/azure-functions-agents-runtime/blob/main/docs/front-matter-spec.md)
- [Microsoft - Flex Consumption plan](https://learn.microsoft.com/azure/azure-functions/flex-consumption-plan)
- [Microsoft - Deploy Functions with GitHub Actions](https://learn.microsoft.com/azure/azure-functions/functions-how-to-github-actions)
- [Microsoft - Key Vault references](https://learn.microsoft.com/azure/app-service/app-service-key-vault-references)
- [Microsoft - Connect GitHub Actions to Azure with OIDC](https://learn.microsoft.com/azure/developer/github/connect-from-azure-openid-connect)
- [HashiCorp - Terraform style guide](https://developer.hashicorp.com/terraform/language/style)
- [GitHub - Using environments for deployment](https://docs.github.com/actions/deployment/targeting-different-environments/using-environments-for-deployment)
