from __future__ import annotations

import logging

import azure.functions as func

from agent_runtime import evaluate_jit_access_prompt, evaluate_jit_access_request, load_agent_definition

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
logger = logging.getLogger(__name__)


@app.route(route="agent/jit-access", methods=["POST"])
def start_jit_access_agent(req: func.HttpRequest) -> func.HttpResponse:
    try:
        body = req.get_json()
    except ValueError:
        return func.HttpResponse(
            '{"error":"Request body must be valid JSON."}',
            status_code=400,
            mimetype="application/json",
        )

    try:
        result = evaluate_jit_access_request(body, dict(req.headers))
    except ValueError as exc:
        logger.warning("Invalid request: %s", exc)
        return func.HttpResponse(
            f'{{"error":"{str(exc)}"}}',
            status_code=400,
            mimetype="application/json",
        )

    return func.HttpResponse(result.to_json(), status_code=200, mimetype="application/json")


@app.route(route="agent/jit-access-nl", methods=["POST"])
def start_jit_access_agent_nl(req: func.HttpRequest) -> func.HttpResponse:
    try:
        body = req.get_json()
    except ValueError:
        return func.HttpResponse(
            '{"error":"Request body must be valid JSON."}',
            status_code=400,
            mimetype="application/json",
        )

    try:
        result = evaluate_jit_access_prompt(body.get("prompt", ""), dict(req.headers))
    except ValueError as exc:
        logger.warning("Invalid request: %s", exc)
        return func.HttpResponse(
            f'{{"error":"{str(exc)}"}}',
            status_code=400,
            mimetype="application/json",
        )

    return func.HttpResponse(result.to_json(), status_code=200, mimetype="application/json")


@app.route(route="agent/manifest", methods=["GET"])
def get_agent_manifest(req: func.HttpRequest) -> func.HttpResponse:
    manifest = load_agent_definition()
    return func.HttpResponse(manifest.to_json(), status_code=200, mimetype="application/json")
