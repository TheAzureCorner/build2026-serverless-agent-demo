# Build 2026 Serverless Agent Demo

This repository is a focused Azure Functions demo for the Build 2026 serverless agent story: a guarded JIT access agent evaluates a request, enforces minimal-privilege rules, and dispatches a GitHub workflow only after the request satisfies the policy boundary.

## Current Shape

- `function_app.py` exposes the live demo routes.
- `agent_runtime.py` holds the guardrail evaluation and GitHub workflow dispatch logic.
- `jit-admin.agent.md` contains the declarative agent instructions and trigger metadata.
- `agents.config.yaml` and `mcp.json` describe the agent/runtime and tool surface for the demo story.
- `test_harness.py` exercises the local manifest, approved path, and denied path.

## Routes

- `GET /api/agent/manifest`
- `POST /api/agent/jit-access`

## Local Run

1. Create and activate a Python virtual environment.
2. Install dependencies from `requirements.txt`.
3. Copy `local.settings.example.json` to `local.settings.json` and fill in any local values you need.
4. Start the Azure Functions host with `func start`.
5. Run `python test_harness.py`.

The harness will print:

- the current agent manifest,
- one approved request response,
- one denied request response.

## GitHub Workflow Mode

By default, the repository runs in mock GitHub mode with `LOCAL_MOCK_GITHUB=true`.

To switch to live dispatch:

1. Set `LOCAL_MOCK_GITHUB=false` in `local.settings.json`.
2. Fill in `GITHUB_OWNER`, `GITHUB_REPO`, `GITHUB_WORKFLOW_ID`, and `GITHUB_TOKEN`.
3. Push `.github/workflows/jit-access.yml` to the target GitHub repository.

## Settings Boundary

- `local.settings.json` is for local development only and should stay out of source control.
- Azure-hosted execution reads the same values from the Function App Application Settings in Azure, not from your local machine.
- `local.settings.example.json` exists only as a safe template for local setup.

## Demo Point

The implementation is intentionally narrow: the value is not generic automation, it is that the serverless agent checks user context, approval state, scope, and duration before invoking the downstream tool.
