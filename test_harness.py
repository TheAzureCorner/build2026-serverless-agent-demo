from __future__ import annotations

import base64
import json
from typing import Any

import requests

LOCAL_MANIFEST_URL = "http://localhost:7071/api/agent/manifest"
LOCAL_TRIGGER_URL = "http://localhost:7071/api/agent/jit-access"


def _b64url(data: dict[str, Any]) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def build_mock_jwt() -> str:
    header = {"alg": "none", "typ": "JWT"}
    payload = {
        "aud": "api://local-agent",
        "iss": "https://login.microsoftonline.com/mock/v2.0",
        "tid": "00000000-0000-0000-0000-000000000000",
        "oid": "11111111-1111-1111-1111-111111111111",
        "sub": "11111111-1111-1111-1111-111111111111",
        "name": "Local Test User",
        "preferred_username": "local.user@example.com",
        "scp": "Agent.Execute",
        "exp": 4070908800,
        "iat": 1700000000,
    }
    return f"{_b64url(header)}.{_b64url(payload)}.signature"


def build_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {build_mock_jwt()}",
        "Content-Type": "application/json",
    }


def fetch_manifest() -> dict[str, Any]:
    response = requests.get(LOCAL_MANIFEST_URL, headers=build_headers(), timeout=30)
    response.raise_for_status()
    return response.json()


def submit_request(payload: dict[str, Any]) -> dict[str, Any]:
    headers = build_headers()
    response = requests.post(LOCAL_TRIGGER_URL, headers=headers, json=payload, timeout=30)
    response.raise_for_status()
    return response.json()


def main() -> None:
    approved_payload = {
        "resourceScope": "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/demo-rg/providers/Microsoft.Web/sites/demo-app",
        "requestedHours": 2,
        "justification": "Primary on-call needs temporary access to mitigate a production incident during the demo.",
        "managerApproved": True,
        "approvalTicket": "INC-4521",
        "onCall": True,
        "incidentId": "INC-4521",
    }
    denied_payload = {
        "resourceScope": "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/demo-rg/providers/Microsoft.Web/sites/demo-app",
        "requestedHours": 6,
        "justification": "Need broad access for convenience.",
        "managerApproved": False,
        "approvalTicket": "",
        "onCall": False,
        "incidentId": "INC-9999",
    }

    print("Agent manifest:")
    print(json.dumps(fetch_manifest(), indent=2, sort_keys=True))

    print("\nApproved request response:")
    print(json.dumps(submit_request(approved_payload), indent=2, sort_keys=True))

    print("\nDenied request response:")
    print(json.dumps(submit_request(denied_payload), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
