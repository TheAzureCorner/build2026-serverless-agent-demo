from __future__ import annotations

import base64
import json
import logging
import os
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
    decision: str
    summary: str
    next_step: str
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


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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


def dispatch_github_workflow(payload: dict[str, Any], identity: RequestIdentity) -> dict[str, Any]:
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


def evaluate_jit_access_request(body: dict[str, Any], headers: dict[str, str]) -> AgentResponse:
    if not isinstance(body, dict):
        raise ValueError("Request body must be a JSON object.")

    identity = build_request_identity(headers)
    payload = normalize_request(body)
    checks = check_policy(payload)
    denied_checks = [check for check in checks if not check["passed"]]

    if denied_checks:
        return AgentResponse(
            decision="deny",
            summary="The serverless agent denied the JIT access request.",
            next_step="Fix the failed guardrails and resubmit the request.",
            requested_hours=payload["requested_hours"],
            max_hours=DEFAULT_MAX_JIT_HOURS,
            resource_scope=payload["resource_scope"],
            approval_ticket=payload["approval_ticket"],
            identity=asdict(identity),
            github_dispatch={"mode": "none", "status": "not_attempted"},
            policy_checks=checks,
            demo_story={
                "hosting": "Azure Functions",
                "identity_boundary": "Request evaluated in user context before any tool call.",
                "takeaway": "Blast radius is limited by guardrails before the agent dispatches automation.",
            },
        )

    github_dispatch = dispatch_github_workflow(payload, identity)
    return AgentResponse(
        decision="approve",
        summary="The serverless agent approved the request and dispatched the GitHub workflow.",
        next_step="Show the GitHub workflow run and the Function App AI tab to close the demo.",
        requested_hours=payload["requested_hours"],
        max_hours=DEFAULT_MAX_JIT_HOURS,
        resource_scope=payload["resource_scope"],
        approval_ticket=payload["approval_ticket"],
        identity=asdict(identity),
        github_dispatch=github_dispatch,
        policy_checks=checks,
        demo_story={
            "hosting": "Azure Functions",
            "identity_boundary": "User context is evaluated before invoking the external workflow.",
            "takeaway": "The demo shows a minimal-privilege serverless agent with explicit approval boundaries.",
        },
    )


def _detect_tool_need(user_text: str) -> bool:
    trigger_words = (
        "policy",
        "knowledge",
        "internal",
        "customer",
        "runbook",
        "approved",
        "who owns",
        "what is the process",
        "where do i find",
    )
    lowered = user_text.lower()
    return any(trigger in lowered for trigger in trigger_words)


def _build_mock_reasoning_step(state: ReasoningState) -> AgentStepResult:
    user_message = state.request.get("user_intent", "")
    needs_tool = _detect_tool_need(user_message) and not state.history
    if needs_tool:
        return AgentStepResult(
            mode="mock",
            message="Tool call required for internal knowledge lookup.",
            requires_tool=True,
            tool_name="query_corporate_knowledge",
            tool_arguments={"question": user_message, "user_oid": state.user_oid, "execution_id": state.execution_id},
            history_entry={
                "role": "assistant",
                "type": "tool_request",
                "content": "Requesting query_corporate_knowledge for the enterprise question.",
            },
        )

    final_answer = (
        f"Mock final answer for execution {state.execution_id}: "
        f"{user_message or 'No user intent provided.'}"
    )
    return AgentStepResult(
        mode="mock",
        message=final_answer,
        requires_tool=False,
        final_answer=final_answer,
        history_entry={
            "role": "assistant",
            "type": "final",
            "content": final_answer,
        },
    )


def _safe_client_call(obj: Any, method_names: Iterable[str], *args: Any, **kwargs: Any) -> Any:
    for name in method_names:
        method = getattr(obj, name, None)
        if callable(method):
            return method(*args, **kwargs)
    raise AttributeError(f"None of the methods {tuple(method_names)} exist on {type(obj).__name__}.")


def _run_agent_with_sdk(state: ReasoningState) -> AgentStepResult:
    endpoint = os.getenv("AZURE_AI_PROJECT_ENDPOINT", "").strip()
    if not endpoint:
        raise ValueError("AZURE_AI_PROJECT_ENDPOINT is required for SDK execution.")

    delegated_context = DelegatedCredentialContext.from_dict(state.delegated_credential)
    credential = delegated_context.build_credential()
    project_client = create_project_client(endpoint, credential)
    function_tool = build_function_tool()

    agent_client = getattr(project_client, "agents", None)
    if agent_client is None:
        raise AttributeError("The installed azure-ai-projects package does not expose an agents client.")

    agent_name = os.getenv("AZURE_AI_AGENT_NAME", DEFAULT_AGENT_NAME)
    instructions = DEFAULT_SYSTEM_PROMPT

    agent = None
    try:
        agent = _safe_client_call(
            agent_client,
            ("get_agent", "get", "retrieve_agent"),
            agent_name,
        )
    except Exception:
        try:
            agent = _safe_client_call(
                agent_client,
                ("create_agent", "create"),
                model=DEFAULT_MODEL_DEPLOYMENT,
                name=agent_name,
                instructions=instructions,
                tools=[function_tool],
            )
        except Exception:
            agent = None

    if agent is None:
        raise RuntimeError("Unable to create or retrieve the AI project agent.")

    thread = None
    try:
        thread = _safe_client_call(project_client, ("create_thread",), metadata={"execution_id": state.execution_id})
    except Exception:
        thread_client = getattr(project_client, "threads", None)
        if thread_client is not None:
            thread = _safe_client_call(thread_client, ("create", "create_thread"), metadata={"execution_id": state.execution_id})

    if thread is None:
        raise RuntimeError("Unable to create a thread for the agent run.")

    user_message = state.request.get("user_intent", "")
    messages_client = getattr(thread, "messages", None)
    if messages_client is not None:
        try:
            _safe_client_call(messages_client, ("create", "add", "append"), role="user", content=user_message)
        except Exception:
            pass

    runs_client = getattr(project_client, "runs", None)
    if runs_client is not None:
        try:
            run = _safe_client_call(
                runs_client,
                ("create_and_process", "create_run", "create"),
                thread_id=getattr(thread, "id", None),
                agent_id=getattr(agent, "id", None),
                instructions=instructions,
            )
            status = getattr(run, "status", None) or getattr(run, "state", None)
            if status and str(status).lower() not in {"completed", "succeeded", "success"}:
                return AgentStepResult(
                    mode="sdk",
                    message=f"Agent run returned status {status}.",
                    requires_tool=False,
                    final_answer=f"Agent run returned status {status}.",
                    history_entry={"role": "assistant", "type": "run_status", "content": str(status)},
                )
        except Exception as sdk_error:
            logger.warning("SDK run path failed; falling back to heuristic response: %s", sdk_error)

    if _detect_tool_need(user_message):
        return AgentStepResult(
            mode="sdk",
            message="Tool call required for internal knowledge lookup.",
            requires_tool=True,
            tool_name="query_corporate_knowledge",
            tool_arguments={"question": user_message, "user_oid": state.user_oid, "execution_id": state.execution_id},
            history_entry={
                "role": "assistant",
                "type": "tool_request",
                "content": "Requesting query_corporate_knowledge for the enterprise question.",
            },
        )

    final_answer = f"Agent completed with no tool call needed for: {user_message}"
    return AgentStepResult(
        mode="sdk",
        message=final_answer,
        requires_tool=False,
        final_answer=final_answer,
        history_entry={"role": "assistant", "type": "final", "content": final_answer},
    )


def execute_agent_reasoning_step(state_dict: dict[str, Any]) -> dict[str, Any]:
    state = ReasoningState.from_dict(state_dict)
    try:
        if os.getenv("LOCAL_MOCK_AGENT_RUN", "false").lower() == "true":
            result = _build_mock_reasoning_step(state)
        else:
            try:
                result = _run_agent_with_sdk(state)
            except Exception as sdk_error:
                logger.warning("Falling back to mock reasoning because SDK execution failed: %s", sdk_error)
                result = _build_mock_reasoning_step(state)

        state.step += 1
        state.history.append(result.history_entry)
        state.requires_tool = result.requires_tool
        state.tool_name = result.tool_name
        state.tool_arguments = result.tool_arguments
        state.final_answer = result.final_answer
        state.error = None
        return {"state": state.as_dict(), "result": result.as_dict()}
    except Exception as exc:
        state.error = str(exc)
        state.history.append(
            {
                "role": "assistant",
                "type": "error",
                "content": str(exc),
            }
        )
        return {
            "state": state.as_dict(),
            "result": {
                "mode": "error",
                "message": str(exc),
                "requires_tool": False,
                "tool_name": None,
                "tool_arguments": {},
                "final_answer": None,
                "history_entry": {"role": "assistant", "type": "error", "content": str(exc)},
            },
        }


def execute_tool_step(tool_request: dict[str, Any]) -> dict[str, Any]:
    tool_name = tool_request.get("tool_name")
    arguments = dict(tool_request.get("tool_arguments", {}))
    execution_id = tool_request.get("execution_id")
    user_oid = tool_request.get("user_oid")

    try:
        if tool_name != "query_corporate_knowledge":
            raise ValueError(f"Unsupported tool: {tool_name}")

        question = arguments.get("question", "")
        output = query_corporate_knowledge(question, user_oid=user_oid, execution_id=execution_id)
        history_entry = {
            "role": "tool",
            "tool_name": tool_name,
            "content": output,
        }
        return ToolExecutionResult(tool_name=tool_name, output=output, history_entry=history_entry).as_dict()
    except Exception as exc:
        logger.exception("Tool execution failed for execution_id=%s", execution_id)
        return {
            "tool_name": tool_name,
            "output": {
                "error": str(exc),
                "execution_id": execution_id,
                "user_oid": user_oid,
            },
            "history_entry": {
                "role": "tool",
                "tool_name": tool_name,
                "content": {"error": str(exc)},
            },
        }
