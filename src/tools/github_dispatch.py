from __future__ import annotations

import os

import requests
from azure_functions_agents import tool


@tool
async def github_workflow_dispatch(
    requester: str,
    resource_scope: str,
    requested_hours: int,
    approval_ticket: str,
    incident_id: str,
    justification: str,
) -> str:
    """Dispatch the JIT access GitHub Actions workflow after all guardrails pass."""
    owner = os.getenv("GITHUB_OWNER")
    repo = os.getenv("GITHUB_REPO")
    workflow_id = os.getenv("GITHUB_WORKFLOW_ID", "jit-access.yml")
    ref = os.getenv("GITHUB_REF", "main")

    if os.getenv("LOCAL_MOCK_GITHUB", "true").lower() == "true":
        return (
            f"[MOCK] Workflow dispatch simulated. "
            f"workflow={workflow_id} repo={owner}/{repo} ref={ref} "
            f"requester={requester} scope={resource_scope} hours={requested_hours} ticket={approval_ticket}"
        )

    token = os.getenv("GITHUB_TOKEN")
    if not all([token, owner, repo, workflow_id]):
        return "ERROR: GitHub dispatch requires GITHUB_TOKEN, GITHUB_OWNER, GITHUB_REPO, and GITHUB_WORKFLOW_ID."

    url = f"https://api.github.com/repos/{owner}/{repo}/actions/workflows/{workflow_id}/dispatches"
    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json={
            "ref": ref,
            "inputs": {
                "requester": requester,
                "resourceScope": resource_scope,
                "requestedHours": str(requested_hours),
                "approvalTicket": approval_ticket or "",
                "incidentId": incident_id or "",
                "justification": justification,
            },
        },
        timeout=30,
    )

    if response.status_code != 204:
        return f"ERROR: Dispatch failed with status {response.status_code}: {response.text}"

    return f"Workflow dispatched. workflow={workflow_id} repo={owner}/{repo} ref={ref}"
