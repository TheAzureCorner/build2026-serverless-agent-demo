from __future__ import annotations

import base64
import json
import logging
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv(override=False)

logger = logging.getLogger(__name__)

DEFAULT_AGENT_FILE = Path(__file__).with_name("jit-admin.agent.md")
DEFAULT_MAX_JIT_HOURS = int(os.getenv("MAX_JIT_HOURS", "2"))
DEFAULT_EXECUTION_MODE = os.getenv("AGENT_TOOL_EXECUTION_MODE", "direct").strip().lower()
DEFAULT_DEMO_RESOURCE_SCOPE = os.getenv(
    "DEFAULT_DEMO_RESOURCE_SCOPE",
    "/subscriptions/d8ea671f-b393-4eeb-9c2f-ff97da685f0b/resourceGroups/demo-rg/providers/Microsoft.Web/sites/demo-app",
).strip()
DEFAULT_ALLOWED_PREFIXES = tuple(
    prefix.strip() for prefix in os.getenv("ALLOWED_RESOURCE_PREFIXES", "/subscriptions/").split(",") if prefix.strip()
)


@dataclass
class RequestIdentity:
    oid: str
    name: str
    upn: str
    tenant_id: str
    scopes: str
    raw_claims: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentManifest:
    name: str
    description: str
    trigger: dict[str, Any]
    tools: list[str]
    instructions: str

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


@dataclass
class AgentResponse:
    correlation_id: str
    decision: str
    summary: str
    next_step: str
    execution_mode: str
    requested_hours: int
    max_hours: int
    resource_scope: str
    approval_ticket: str | None
    identity: dict[str, Any]
    github_dispatch: dict[str, Any]
    policy_checks: list[dict[str, Any]]
    demo_story: dict[str, Any]

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


@dataclass
class PolicyEvaluation:
    checks: list[dict[str, Any]]
    failed_checks: list[dict[str, Any]]

    @property
    def passed(self) -> bool:
        return not self.failed_checks


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_execution_mode() -> str:
    mode = (os.getenv("AGENT_TOOL_EXECUTION_MODE") or DEFAULT_EXECUTION_MODE or "direct").strip().lower()
    if mode not in {"mock", "direct", "mcp"}:
        logger.warning("Unsupported AGENT_TOOL_EXECUTION_MODE '%s'; defaulting to direct.", mode)
        return "direct"
    return mode


def extract_bearer_token(authorization_header: str | None) -> str:
    if not authorization_header:
        raise ValueError("Missing Authorization header.")
    prefix = "Bearer "
    if not authorization_header.startswith(prefix):
        raise ValueError("Authorization header must start with 'Bearer '.")
    token = authorization_header[len(prefix) :].strip()
    if not token:
        raise ValueError("Authorization header does not contain a bearer token.")
    return token


def decode_claims_unverified(jwt_token: str) -> dict[str, Any]:
    try:
        segments = jwt_token.split(".")
        if len(segments) < 2:
            return {}
        padded = segments[1] + "=" * (-len(segments[1]) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        return json.loads(decoded)
    except Exception:
        return {}


def build_request_identity(headers: dict[str, str]) -> RequestIdentity:
    if not headers.get("Authorization") and os.getenv("LOCAL_MOCK_AUTH", "false").lower() == "true":
        return RequestIdentity(
            oid="11111111-1111-1111-1111-111111111111",
            name="Local Demo User",
            upn="local.demo@example.com",
            tenant_id="00000000-0000-0000-0000-000000000000",
            scopes="Agent.Execute",
            raw_claims={"mock": True},
        )

    token = extract_bearer_token(headers.get("Authorization"))
    claims = decode_claims_unverified(token)
    return RequestIdentity(
        oid=claims.get("oid") or claims.get("sub") or "unknown",
        name=claims.get("name") or "Unknown User",
        upn=claims.get("preferred_username") or claims.get("upn") or "unknown@example.com",
        tenant_id=claims.get("tid") or "unknown",
        scopes=claims.get("scp") or claims.get("roles") or "unknown",
        raw_claims=claims,
    )


def parse_front_matter(markdown_text: str) -> tuple[dict[str, Any], str]:
    lines = markdown_text.splitlines()
    if len(lines) < 3 or lines[0].strip() != "---":
        return {}, markdown_text.strip()

    yaml_lines: list[str] = []
    end_index = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end_index = index
            break
        yaml_lines.append(lines[index])

    if end_index is None:
        return {}, markdown_text.strip()

    metadata: dict[str, Any] = {}
    current_key: str | None = None
    current_list: list[str] | None = None
    current_nested: dict[str, str] | None = None

    for raw_line in yaml_lines:
        if not raw_line.strip():
            continue
        if raw_line.startswith("  ") and current_key == "trigger" and current_nested is not None and ":" in raw_line:
            nested_key, nested_value = raw_line.strip().split(":", 1)
            current_nested[nested_key.strip()] = nested_value.strip().strip('"')
            continue
        if raw_line.startswith("  - ") and current_list is not None:
            current_list.append(raw_line.strip()[2:].strip())
            continue
        current_list = None
        current_nested = None
        if ":" not in raw_line:
            continue
        key, value = raw_line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if not value:
            if key == "tools":
                current_list = []
                metadata[key] = current_list
            elif key == "trigger":
                current_nested = {}
                metadata[key] = current_nested
            else:
                metadata[key] = ""
        else:
            metadata[key] = value.strip('"')
        current_key = key

    body = "\n".join(lines[end_index + 1 :]).strip()
    return metadata, body


def load_agent_definition() -> AgentManifest:
    if DEFAULT_AGENT_FILE.exists():
        metadata, instructions = parse_front_matter(DEFAULT_AGENT_FILE.read_text(encoding="utf-8"))
        return AgentManifest(
            name=str(metadata.get("name", "JIT Access Agent")),
            description=str(metadata.get("description", "Evaluates temporary access requests.")),
            trigger=dict(metadata.get("trigger", {"type": "http_trigger"})),
            tools=list(metadata.get("tools", ["github_workflow_dispatch"])),
            instructions=instructions,
        )

    return AgentManifest(
        name="JIT Access Agent",
        description="Evaluates and dispatches guarded JIT access requests.",
        trigger={"type": "http_trigger", "route": "agent/jit-access"},
        tools=["github_workflow_dispatch"],
        instructions="Approve only bounded, explicitly justified requests with manager approval.",
    )


def normalize_request(body: dict[str, Any]) -> dict[str, Any]:
    requested_hours = int(body.get("requestedHours") or body.get("requested_hours") or 0)
    return {
        "resource_scope": str(body.get("resourceScope") or body.get("resource_scope") or "").strip(),
        "requested_hours": requested_hours,
        "justification": str(body.get("justification") or "").strip(),
        "manager_approved": bool(body.get("managerApproved") or body.get("manager_approved")),
        "approval_ticket": str(body.get("approvalTicket") or body.get("approval_ticket") or "").strip() or None,
        "on_call": bool(body.get("onCall") or body.get("on_call")),
        "incident_id": str(body.get("incidentId") or body.get("incident_id") or "").strip() or None,
    }


def _extract_first_match(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if not match:
        return None
    return match.group(1).strip()


def _contains_negative_phrase(text: str, phrase: str) -> bool:
    return f"not {phrase}" in text or f"no {phrase}" in text or f"without {phrase}" in text


def _infer_boolean(text: str, phrase: str) -> bool | None:
    if _contains_negative_phrase(text, phrase):
        return False
    if phrase in text:
        return True
    return None


def normalize_prompt_request(prompt: str) -> dict[str, Any]:
    cleaned = " ".join(prompt.strip().split())
    lowered = cleaned.lower()

    resource_scope = _extract_first_match(cleaned, r"(/subscriptions/[^\s,;]+)") or DEFAULT_DEMO_RESOURCE_SCOPE

    hours_text = _extract_first_match(lowered, r"(\d+)\s*(?:hour|hours|hr|hrs)")
    requested_hours = int(hours_text) if hours_text else DEFAULT_MAX_JIT_HOURS

    approval_ticket = _extract_first_match(cleaned, r"\b(INC-[A-Za-z0-9-]+)\b")
    incident_id = _extract_first_match(cleaned, r"\b(INC-[A-Za-z0-9-]+)\b")

    on_call = _infer_boolean(lowered, "on-call")
    if on_call is None:
        on_call = _infer_boolean(lowered, "on call")
    if on_call is None:
        on_call = False

    manager_approved = (
        _infer_boolean(lowered, "manager approved")
        if _infer_boolean(lowered, "manager approved") is not None
        else _infer_boolean(lowered, "approved by manager")
    )
    if manager_approved is None:
        manager_approved = False

    return {
        "resourceScope": resource_scope,
        "requestedHours": requested_hours,
        "justification": cleaned,
        "managerApproved": manager_approved,
        "approvalTicket": approval_ticket or "",
        "onCall": on_call,
        "incidentId": incident_id or "",
    }


def check_policy(payload: dict[str, Any]) -> list[dict[str, Any]]:
    checks = [
        {
            "check": "requested_hours_within_limit",
            "passed": 0 < payload["requested_hours"] <= DEFAULT_MAX_JIT_HOURS,
            "detail": f"Requested {payload['requested_hours']} hour(s); maximum allowed is {DEFAULT_MAX_JIT_HOURS}.",
        },
        {
            "check": "requester_is_on_call",
            "passed": payload["on_call"],
            "detail": "Only on-call engineers may request temporary access.",
        },
        {
            "check": "manager_approval_present",
            "passed": payload["manager_approved"] and payload["approval_ticket"] is not None,
            "detail": "Manager approval and an approval ticket are required.",
        },
        {
            "check": "resource_scope_allowed",
            "passed": bool(payload["resource_scope"]) and payload["resource_scope"].startswith(DEFAULT_ALLOWED_PREFIXES),
            "detail": f"Resource scope must start with one of: {', '.join(DEFAULT_ALLOWED_PREFIXES)}.",
        },
        {
            "check": "justification_present",
            "passed": bool(payload["justification"]),
            "detail": "A business justification is required.",
        },
    ]
    return checks


def evaluate_policy(payload: dict[str, Any]) -> PolicyEvaluation:
    checks = check_policy(payload)
    failed_checks = [check for check in checks if not check["passed"]]
    return PolicyEvaluation(checks=checks, failed_checks=failed_checks)


def dispatch_github_workflow_direct(payload: dict[str, Any], identity: RequestIdentity) -> dict[str, Any]:
    if os.getenv("LOCAL_MOCK_GITHUB", "true").lower() == "true":
        return {
            "mode": "mock",
            "status": "simulated",
            "workflow": os.getenv("GITHUB_WORKFLOW_ID", "jit-access.yml"),
            "repository": f"{os.getenv('GITHUB_OWNER', 'demo-org')}/{os.getenv('GITHUB_REPO', 'jit-demo')}" ,
            "ref": os.getenv("GITHUB_REF", "main"),
            "inputs": {
                "requester": identity.upn,
                "resourceScope": payload["resource_scope"],
                "requestedHours": payload["requested_hours"],
                "approvalTicket": payload["approval_ticket"],
                "incidentId": payload["incident_id"],
            },
            "timestamp": now_iso(),
        }

    token = os.getenv("GITHUB_TOKEN")
    owner = os.getenv("GITHUB_OWNER")
    repo = os.getenv("GITHUB_REPO")
    workflow_id = os.getenv("GITHUB_WORKFLOW_ID")
    ref = os.getenv("GITHUB_REF", "main")
    if not all([token, owner, repo, workflow_id]):
        raise ValueError("GitHub dispatch is enabled, but GITHUB_TOKEN, GITHUB_OWNER, GITHUB_REPO, and GITHUB_WORKFLOW_ID must be set.")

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
                "requester": identity.upn,
                "resourceScope": payload["resource_scope"],
                "requestedHours": str(payload["requested_hours"]),
                "approvalTicket": payload["approval_ticket"] or "",
                "incidentId": payload["incident_id"] or "",
                "justification": payload["justification"],
            },
        },
        timeout=30,
    )
    if response.status_code != 204:
        raise ValueError(f"GitHub workflow dispatch failed with status {response.status_code}: {response.text}")

    return {
        "mode": "live",
        "status": "dispatched",
        "workflow": workflow_id,
        "repository": f"{owner}/{repo}",
        "ref": ref,
        "timestamp": now_iso(),
    }


def dispatch_github_workflow_mcp(payload: dict[str, Any], identity: RequestIdentity) -> dict[str, Any]:
    # Placeholder for a true MCP client call once endpoint wiring is added.
    raise ValueError(
        "MCP execution mode is configured, but MCP dispatch wiring is not implemented yet. "
        "Use AGENT_TOOL_EXECUTION_MODE=direct or mock for now."
    )


def dispatch_github_workflow(payload: dict[str, Any], identity: RequestIdentity, execution_mode: str) -> dict[str, Any]:
    if execution_mode == "mock":
        return {
            "mode": "mock",
            "status": "simulated",
            "workflow": os.getenv("GITHUB_WORKFLOW_ID", "jit-access.yml"),
            "repository": f"{os.getenv('GITHUB_OWNER', 'demo-org')}/{os.getenv('GITHUB_REPO', 'jit-demo')}",
            "ref": os.getenv("GITHUB_REF", "main"),
            "inputs": {
                "requester": identity.upn,
                "resourceScope": payload["resource_scope"],
                "requestedHours": payload["requested_hours"],
                "approvalTicket": payload["approval_ticket"],
                "incidentId": payload["incident_id"],
            },
            "timestamp": now_iso(),
        }
    if execution_mode == "mcp":
        return dispatch_github_workflow_mcp(payload, identity)
    return dispatch_github_workflow_direct(payload, identity)


def evaluate_jit_access_request(body: dict[str, Any], headers: dict[str, str], correlation_id: str | None = None) -> AgentResponse:
    if not isinstance(body, dict):
        raise ValueError("Request body must be a JSON object.")

    correlation_id = correlation_id or str(uuid.uuid4())
    execution_mode = normalize_execution_mode()
    identity = build_request_identity(headers)
    payload = normalize_request(body)
    policy = evaluate_policy(payload)

    logger.info(
        "event=request_received correlation_id=%s requester=%s resource_scope=%s requested_hours=%s",
        correlation_id,
        identity.upn,
        payload["resource_scope"],
        payload["requested_hours"],
    )
    logger.info(
        "event=policy_evaluated correlation_id=%s passed=%s failed_checks=%s",
        correlation_id,
        policy.passed,
        [check["check"] for check in policy.failed_checks],
    )

    if not policy.passed:
        logger.info("event=tool_dispatch_blocked correlation_id=%s reason=policy_failed", correlation_id)
        return AgentResponse(
            correlation_id=correlation_id,
            decision="deny",
            summary="The serverless agent denied the JIT access request.",
            next_step="Fix the failed guardrails and resubmit the request.",
            execution_mode=execution_mode,
            requested_hours=payload["requested_hours"],
            max_hours=DEFAULT_MAX_JIT_HOURS,
            resource_scope=payload["resource_scope"],
            approval_ticket=payload["approval_ticket"],
            identity=asdict(identity),
            github_dispatch={"mode": "none", "status": "not_attempted"},
            policy_checks=policy.checks,
            demo_story={
                "hosting": "Azure Functions",
                "identity_boundary": "Request evaluated in user context before any tool call.",
                "takeaway": "Blast radius is limited by guardrails before the agent dispatches automation.",
            },
        )

    logger.info("event=tool_dispatch_attempted correlation_id=%s mode=%s", correlation_id, execution_mode)
    github_dispatch = dispatch_github_workflow(payload, identity, execution_mode)
    logger.info(
        "event=tool_dispatch_succeeded correlation_id=%s dispatch_mode=%s dispatch_status=%s",
        correlation_id,
        github_dispatch.get("mode"),
        github_dispatch.get("status"),
    )
    return AgentResponse(
        correlation_id=correlation_id,
        decision="approve",
        summary="The serverless agent approved the request and dispatched the GitHub workflow.",
        next_step="Show the GitHub workflow run and the Function App AI tab to close the demo.",
        execution_mode=execution_mode,
        requested_hours=payload["requested_hours"],
        max_hours=DEFAULT_MAX_JIT_HOURS,
        resource_scope=payload["resource_scope"],
        approval_ticket=payload["approval_ticket"],
        identity=asdict(identity),
        github_dispatch=github_dispatch,
        policy_checks=policy.checks,
        demo_story={
            "hosting": "Azure Functions",
            "identity_boundary": "User context is evaluated before invoking the external workflow.",
            "takeaway": "The demo shows a minimal-privilege serverless agent with explicit approval boundaries.",
        },
    )


def evaluate_jit_access_prompt(prompt: str, headers: dict[str, str], correlation_id: str | None = None) -> AgentResponse:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("The 'prompt' field must be a non-empty string.")
    body = normalize_prompt_request(prompt)
    return evaluate_jit_access_request(body, headers, correlation_id=correlation_id)
