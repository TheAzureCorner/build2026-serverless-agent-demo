# 🤖 Serverless Agents on Azure Functions

[![Serverless Agent CI/CD](https://github.com/TheAzureCorner/build2026-serverless-agent-demo/actions/workflows/deploy.yml/badge.svg)](https://github.com/TheAzureCorner/build2026-serverless-agent-demo/actions/workflows/deploy.yml)
![Terraform](https://img.shields.io/badge/Terraform-1.17-7B42BC?logo=terraform&logoColor=white)
![AzureRM](https://img.shields.io/badge/azurerm-5.x-0078D4?logo=microsoftazure&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-OIDC-2088FF?logo=githubactions&logoColor=white)

You'll deploy a just-in-time (JIT) access agent to Azure Functions and watch it approve or deny requests, then trigger a GitHub workflow. The twist: **the agent's behaviour lives in a markdown file, not in Python**. The demo from MS Build 2026 Local, rebuilt as a lab you can run yourself.

> [!NOTE]
> New to Terraform pipelines? Do [lab-terraform-myfirstpipeline](https://github.com/TheAzureCorner/lab-terraform-myfirstpipeline) first.

---

## 🎯 What you'll learn

- **Serverless agents** - how the [Azure Functions agents runtime](https://github.com/Azure/azure-functions-agents-runtime) turns an `.agent.md` file into HTTP endpoints, a chat UI and an MCP tool
- **Policy as markdown** - the guardrails are plain English that a model enforces, so changing a rule is an edit, not a rewrite
- **Before and after** - the same agent written as ~560 lines of hand-built Python, kept in [before/](before/) so you can compare
- **Keyless Azure** - the Function App reaches Azure OpenAI, storage and Key Vault with managed identities, never keys
- **Guarded automation** - the agent may only call one tool, and only after every guardrail passes

---

## 🏗️ What gets deployed

```mermaid
flowchart LR
    user(["You, curl or<br/>the chat UI"])
    ghwf(["GitHub Actions<br/>jit-access.yml"])

    subgraph rg ["rg-jitagent-demo in UK South"]
        app["Function App<br/>Flex Consumption<br/>Python 3.13"]
        mi["Managed identity"]
        aoai["Azure OpenAI<br/>gpt-5.4-mini"]
        stg["Storage<br/>keys disabled"]
        vault["Key Vault<br/>github-token"]
        mon["App Insights and<br/>Log Analytics"]
    end

    user -->|"function key"| app
    app --- mi
    mi -->|"OpenAI User"| aoai
    mi -->|"Blob, Queue, Table"| stg
    mi -->|"Metrics Publisher"| mon
    app -->|"Secrets User"| vault
    app -->|"approved only"| ghwf

    classDef ci fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef cd fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef gate fill:#fef9c3,stroke:#ca8a04,color:#713f12
    class app,aoai cd
    class mi,vault gate
    class ghwf ci
```

The Function App runs the agent and scales to zero when idle. **No API keys or storage keys exist**: Azure OpenAI, storage and Application Insights all have local auth switched off, and the app signs in with its managed identity. The only secret - a GitHub token - lives in Key Vault, and you put it there yourself, so it never touches Terraform state or this repo.

---

## 🔄 How the pipeline works

```mermaid
flowchart LR
    A["Pull<br/>request"] --> B["CI:<br/>check + plan"]
    B --> C["Merge<br/>to main"]
    C --> D{"Approve?"}
    D -->|"Yes"| E["CD: apply and<br/>deploy agent"]

    classDef ci fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef cd fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef gate fill:#fef9c3,stroke:#ca8a04,color:#713f12
    class B ci
    class E cd
    class D gate
```

- Pull requests **never** deploy - they only show what *would* change.
- On `main`, the pipeline pauses for your approval, applies the exact plan you saw, then ships [src/](src/) to the Function App.
- Curious how each line works? Read the [pipeline deep dive](docs/pipeline.md).

---

## 💷 What it costs

| Resource | Approx. UK South price |
| --- | --- |
| Function App (Flex Consumption, on demand) | First 100,000 GB-s and 250,000 executions a month free - £0 while idle |
| Azure OpenAI gpt-5.4-mini (Global Standard) | £0.57 per 1M input tokens, £3.43 per 1M output tokens |
| Key Vault (Standard) | £0.02 per 10,000 operations |
| Log Analytics | First 5 GB a month free, then £2.20 / GB |
| Storage account | Pennies a month |
| **Total while deployed** | **≈ £0 idle, well under £1 for a demo session** |

> [!WARNING]
> Nothing here charges by the hour, but logs and stored data add up, and an exposed function key costs you tokens. **Destroy the lab at the end of every session** (step 8 below).

---

## ✅ Prerequisites

| You need | Get it |
| --- | --- |
| Azure subscription where you're **Owner** | A free or pay-as-you-go subscription works. It needs Azure OpenAI quota for gpt-5.4-mini in UK South |
| GitHub account | [Fork this repo](https://github.com/TheAzureCorner/build2026-serverless-agent-demo/fork) and keep it **public** (private repos need GitHub Pro for approvals) |
| PowerShell 7, Azure CLI, GitHub CLI, Git | Windows: `winget install Microsoft.PowerShell Microsoft.AzureCLI GitHub.cli Git.Git` <br> macOS: `brew install powershell azure-cli gh git` |
| *Optional, to run locally:* Python 3.13, Azure Functions Core Tools v4, Azurite | [Core Tools](https://learn.microsoft.com/azure/azure-functions/functions-run-local), `npm install -g azurite` |

> [!TIP]
> No installs allowed? [Azure Cloud Shell](https://shell.azure.com) (PowerShell mode) has everything you need to deploy.

---

## ⚡ Quick start

### 1. Clone your fork

```powershell
git clone https://github.com/<you>/build2026-serverless-agent-demo.git
cd build2026-serverless-agent-demo
```

### 2. Run the setup script

```powershell
az login
gh auth login
./scripts/bootstrap.ps1
```

It creates the Terraform state storage, a pipeline identity GitHub signs in as with OIDC, and an approval gate. Want to know what it does? See [docs/setup.md](docs/setup.md).

### 3. Follow the walkthrough below

---

## 🧭 Walkthrough

### 1️⃣ Read the agent

Open [src/jit-admin.agent.md](src/jit-admin.agent.md). That file **is** the agent:

1. The front matter gives it an HTTP trigger at `/api/agent/jit-access` and switches on the built-in chat UI, chat API and MCP tool.
2. The body lists six guardrails in plain English. `$MAX_JIT_HOURS` and `$ALLOWED_RESOURCE_PREFIXES` are filled in from app settings at startup.
3. The decision rules say the agent may call `github_workflow_dispatch` **only** if every guardrail passes.

Now look at [src/function_app.py](src/function_app.py) - it's two lines of code. The only other code is the tool in [src/tools/github_dispatch.py](src/tools/github_dispatch.py).

### 2️⃣ Deploy it

Commit the backend change the setup script made and open a pull request:

```powershell
git switch -c configure-backend
git add terraform/backend.tf
git commit -m "Point Terraform at remote state"
git push -u origin configure-backend
```

1. The **🔍 CI** job plans the lab. Read the plan in the job summary.
2. Merge the pull request. The pipeline runs again on `main` and waits for you.
3. Approve it. **🚀 CD** applies the plan, then deploys `src/` to the Function App.
4. The job summary lists the URLs you'll use next.

### 3️⃣ Ask for access

Grab the app name and a function key:

```powershell
$app = az functionapp list -g rg-jitagent-demo --query "[0].name" -o tsv
$key = az functionapp keys list -g rg-jitagent-demo -n $app --query functionKeys.default -o tsv
$url = "https://$app.azurewebsites.net/api/agent/jit-access"
```

A request that passes every guardrail:

```powershell
$approve = @{
    requester        = 'you@contoso.com'
    resource_scope   = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-ops/providers/Microsoft.Compute/virtualMachines/vm01'
    requested_hours  = 2
    justification    = 'Investigating high CPU on vm01 for INC-2041'
    on_call          = $true
    manager_approved = $true
    approval_ticket  = 'INC-2041'
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri $url -Headers @{ 'x-functions-key' = $key } -ContentType 'application/json' -Body $approve
```

Look for `decision: approve`, every check passing, and a `github_dispatch` result. Until step 4 it says `[MOCK]` - the dispatch is simulated.

Now break a rule - ask for 6 hours with no ticket:

```powershell
$deny = $approve | ConvertFrom-Json | Select-Object * -ExcludeProperty approval_ticket
$deny.requested_hours = 6
Invoke-RestMethod -Method Post -Uri $url -Headers @{ 'x-functions-key' = $key } -ContentType 'application/json' -Body ($deny | ConvertTo-Json)
```

You get `decision: deny`, the failed checks, and `{"status": "not_attempted"}` - the tool was never called.

Prefer plain English? Open `https://<app>.azurewebsites.net/api/agents/jit_admin/` in a browser, paste the function key when asked, and type a request.

### 4️⃣ Go live with GitHub

1. Create a [fine-grained personal access token](https://github.com/settings/personal-access-tokens/new) for **this repo only** with **Actions: Read and write**.
2. Store it in Key Vault (Terraform gave you permission to do this, and nothing else):

   ```powershell
   $kv = az keyvault list -g rg-jitagent-demo --query "[0].name" -o tsv
   az keyvault secret set --vault-name $kv --name github-token --value '<your token>' -o none
   ```

3. Turn on live dispatch and redeploy:

   ```powershell
   gh variable set LIVE_GITHUB_DISPATCH --body true
   gh workflow run deploy.yml
   ```

4. Approve the run, send the approve request from step 3 again, then open **Actions → JIT Access Demo**. The run summary and `jit-request` artifact show what the agent sent.

### 5️⃣ Compare it with the Python

Open [before/agent_runtime.py](before/agent_runtime.py). It's the same agent the hard way: regex parsing of plain English, hand-written policy checks, JWT decoding, response models and its own dispatch code. [docs/before-and-after.md](docs/before-and-after.md) lines the two up side by side.

### 6️⃣ Change the policy without code

1. In [src/jit-admin.agent.md](src/jit-admin.agent.md), add a guardrail: `7. **Business hours**: Deny requests that mention weekends.`
2. Open a pull request, merge, approve.
3. Send a request with "Saturday" in the justification. The agent denies it - and you didn't write a line of Python.

> [!IMPORTANT]
> A model enforcing markdown is **not** a security boundary on its own. Here the requester *says* they're on call and approved - nothing checks. A real system verifies those claims (on-call rota, ticket system, Entra ID groups) in a tool, and keeps the guardrails as the agent's decision logic.

### 7️⃣ Break things on purpose

| Try this | What catches it |
| --- | --- |
| Add random spaces to `terraform/main.tf` | **Check formatting** fails. Fix with `terraform -chdir=terraform fmt` |
| Set `max_jit_hours` default to `12` in `terraform/variables.tf` | **Plan** fails the variable validation - JIT access stays short |
| Call the endpoint without `x-functions-key` | `401 Unauthorized` - `http_auth: function` in the agent's front matter |
| Ask the agent to fetch a web page | It can't - `web_request` is switched off in [src/agents.config.yaml](src/agents.config.yaml) |
| Put `"; rm -rf /` in the justification and go live | Nothing runs - [jit-access.yml](.github/workflows/jit-access.yml) passes inputs as environment variables, never as script text |

### 8️⃣ Clean up

1. **Actions** → **🚀 Serverless Agent CI/CD** → **Run workflow** → tick **Destroy all lab resources** → **Run**.
2. Approve the deployment - destroying needs approval too.
3. Delete the GitHub token you created in step 4.
4. Finished with the lab for good? Remove the setup as well:

```powershell
./scripts/bootstrap.ps1 -Remove
```

---

<details>
<summary><b>💻 Run it on your machine</b></summary>

1. Start Azurite in one terminal:

   ```powershell
   azurite --skipApiVersionCheck --location .azurite
   ```

2. Create `src/local.settings.json` (it's git-ignored). Point it at an Azure OpenAI deployment you can reach with `az login` - for example the one this lab deploys, once you've given yourself **Cognitive Services OpenAI User** on it:

   ```json
   {
     "IsEncrypted": false,
     "Values": {
       "FUNCTIONS_WORKER_RUNTIME": "python",
       "AzureWebJobsStorage": "UseDevelopmentStorage=true",
       "AZURE_FUNCTIONS_AGENTS_PROVIDER": "azure_openai",
       "AZURE_OPENAI_ENDPOINT": "https://<your-account>.openai.azure.com/",
       "AZURE_OPENAI_DEPLOYMENT": "gpt-5.4-mini",
       "MAX_JIT_HOURS": "2",
       "ALLOWED_RESOURCE_PREFIXES": "/subscriptions/",
       "LOCAL_MOCK_GITHUB": "true"
     }
   }
   ```

3. In a second terminal:

   ```powershell
   cd src
   python -m venv .venv; ./.venv/Scripts/Activate.ps1
   pip install -r requirements.txt
   func start
   ```

4. Send the requests from step 3 to `http://localhost:7071/api/agent/jit-access` (no key needed locally), or open `http://localhost:7071/api/agents/jit_admin/`.

The Python version runs the same way from `before/` with `func start` (add `"LOCAL_MOCK_AUTH": "true"` to its settings). It doesn't need a model at all, which is rather the point: every rule is hard-coded. Its plain-English route is `/api/agent/jit-access-nl` with a `{"prompt": "..."}` body.

</details>

---

## 📁 Repository layout

```text
.
├── .github/
│   ├── workflows/deploy.yml      the CI/CD pipeline
│   ├── workflows/jit-access.yml  the workflow the agent dispatches
│   └── dependabot.yml            keeps versions up to date
├── before/                       the same agent in hand-written Python (not deployed)
├── docs/
│   ├── setup.md                  what the setup script does
│   ├── pipeline.md               the pipeline, line by line
│   └── before-and-after.md       Python vs agent.md, side by side
├── scripts/
│   └── bootstrap.ps1             one-off Azure + GitHub setup
├── src/                          the agent - this is what gets deployed
│   ├── jit-admin.agent.md        instructions, guardrails and trigger
│   ├── agents.config.yaml        model, timeout, tool switches
│   ├── function_app.py           two lines of code
│   ├── tools/github_dispatch.py  the only tool the agent can call
│   ├── host.json  requirements.txt  .funcignore
├── terraform/
│   ├── terraform.tf              Terraform + provider versions
│   ├── backend.tf                where state lives
│   ├── locals.tf  main.tf        names, tags, resource group
│   ├── function.tf               Function App, storage, identity
│   ├── ai.tf                     Azure OpenAI + gpt-5.4-mini
│   ├── keyvault.tf               Key Vault for the GitHub token
│   ├── monitoring.tf             Log Analytics + App Insights
│   ├── variables.tf  outputs.tf
│   ├── .terraform.lock.hcl       exact provider versions (commit it!)
│   └── .tflint.hcl               lint rules
└── README.md
```

<details>
<summary><b>🛡️ Best practices used in this lab</b></summary>

| Practice | Where |
| --- | --- |
| OIDC sign-in - no Azure secrets stored in GitHub | [deploy.yml](.github/workflows/deploy.yml), [bootstrap.ps1](scripts/bootstrap.ps1) |
| Pipeline can only hand out the seven roles the lab needs | Conditional **Role Based Access Control Administrator** in [bootstrap.ps1](scripts/bootstrap.ps1) |
| No keys: Azure OpenAI, storage and App Insights accept Entra ID only | [ai.tf](terraform/ai.tf), [function.tf](terraform/function.tf), [monitoring.tf](terraform/monitoring.tf) |
| The one secret lives in Key Vault, outside Terraform state | [keyvault.tf](terraform/keyvault.tf) |
| Agent has one tool and no open web access | [agents.config.yaml](src/agents.config.yaml) |
| Endpoints need a function key | [jit-admin.agent.md](src/jit-admin.agent.md) |
| Workflow inputs from the agent can't inject shell commands | [jit-access.yml](.github/workflows/jit-access.yml) |
| HTTPS only, TLS 1.2, basic-auth publishing off | [function.tf](terraform/function.tf) |

Sources: [Azure Functions agents runtime](https://github.com/Azure/azure-functions-agents-runtime) · [Flex Consumption plan](https://learn.microsoft.com/azure/azure-functions/flex-consumption-plan) · [Key Vault references](https://learn.microsoft.com/azure/app-service/app-service-key-vault-references) · [GitHub: script injection](https://docs.github.com/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions#understanding-the-risk-of-script-injections) · [Microsoft: OIDC for GitHub](https://learn.microsoft.com/azure/developer/github/connect-from-azure-openid-connect)

</details>

<details>
<summary><b>🆘 Troubleshooting</b></summary>

| Problem | Fix |
| --- | --- |
| **Check formatting** fails | Run `terraform -chdir=terraform fmt` and commit |
| `REPLACE_ME` error on **Init** | Run `./scripts/bootstrap.ps1` and commit `terraform/backend.tf` |
| `AADSTS700213` sign-in error | Repo name or branch doesn't match the identity - re-run the setup script |
| `AuthorizationFailed` | New permissions can take a few minutes - re-run the job |
| `InsufficientQuota` on the model deployment | Request gpt-5.4-mini Global Standard quota in UK South, or lower `model_capacity` |
| Flex Consumption not available | Check `az functionapp list-flexconsumption-locations` and set `location` to a listed region |
| Agent answers `401` / `PermissionDenied` from Azure OpenAI | The role assignment is still propagating - wait a few minutes and try again |
| `github_dispatch` still says `[MOCK]` | Set `LIVE_GITHUB_DISPATCH` to `true` and re-run the pipeline (step 4) |
| Live dispatch fails with `403` | The token needs **Actions: Read and write** on this repo |
| Dependabot pull requests fail at **Init** | Expected - Dependabot can't sign in to Azure. Merge it and `main` will plan it |

</details>

---

## 🏆 Next steps

Try the Bronze, Silver and Gold challenges at the end of the [pipeline deep dive](docs/pipeline.md).

> [!NOTE]
> This is a learning lab. For production, also consider verifying on-call and approval claims in a tool instead of trusting the request, Entra ID auth on the endpoints (`http_auth: entra`), private endpoints, and evaluating the agent's decisions before every change.
