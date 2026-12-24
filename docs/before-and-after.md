# ⚖️ Before and after

This repo holds the same JIT access agent twice. [before/](../before/) is how it was first built: hand-written Python. [src/](../src/) is how it runs now: a markdown file on the Azure Functions agents runtime. **Only `src/` is deployed** - `before/` stays so you can see what moved out of code.

---

## 📏 By the numbers

| | `before/` - Python | `src/` - agent.md |
| --- | --- | --- |
| Python you maintain | 558 lines ([agent_runtime.py](../before/agent_runtime.py) 494 + [function_app.py](../before/function_app.py) 64) | 64 lines ([function_app.py](../src/function_app.py) 4 + [tools/github_dispatch.py](../src/tools/github_dispatch.py) 60) |
| Policy | Hard-coded checks in `check_policy()` | Six plain-English guardrails in [jit-admin.agent.md](../src/jit-admin.agent.md) (39 lines) |
| Understanding plain English | Regex and keyword matching in `normalize_prompt_request()` | The model reads the request |
| HTTP routes | Three hand-written `@app.route` handlers, plus their error handling | Generated from the front matter: trigger route, chat UI, chat API, chat stream, MCP tool |
| Conversation history | None | Built in, stored in Blob Storage |
| Changing a rule | Edit Python, test, redeploy | Edit a sentence, redeploy |

---

## 🔍 The same rule, twice

The access window guardrail in [before/agent_runtime.py](../before/agent_runtime.py):

```python
{
    "check": "requested_hours_within_limit",
    "passed": 0 < payload["requested_hours"] <= DEFAULT_MAX_JIT_HOURS,
    "detail": f"Requested {payload['requested_hours']} hour(s); maximum allowed is {DEFAULT_MAX_JIT_HOURS}.",
},
```

...which only works because `normalize_prompt_request()` first dug the number out of free text:

```python
hours_text = _extract_first_match(lowered, r"(\d+)\s*(?:hour|hours|hr|hrs)")
requested_hours = int(hours_text) if hours_text else DEFAULT_MAX_JIT_HOURS
```

Ask the Python for "half a day" and the regex finds nothing, so it quietly assumes the maximum. The same rule in [src/jit-admin.agent.md](../src/jit-admin.agent.md):

```markdown
4. **Access window**: Requested hours must be between 1 and $MAX_JIT_HOURS (inclusive).
```

---

## 🔁 What moved where

| Job | `before/` | `src/` |
| --- | --- | --- |
| Parse the request | Python | The model |
| Enforce guardrails | Python | The model, following the markdown |
| Decide whether to act | Python `if` | The model, following the decision rules |
| Call GitHub | Python | Python - the one tool the agent may call |
| Routes, auth, sessions, telemetry | Python + Functions | The agents runtime |
| Model, identity, secrets, scale | n/a | **Infrastructure** - [terraform/](../terraform/) |

That last row is the point: the complexity didn't vanish, it **moved into infrastructure** you declare once and reuse - a model deployment, managed identities, Key Vault, a Flex Consumption plan.

---

## ⚠️ The trade-off

| | Python | agent.md |
| --- | --- | --- |
| Same input, same answer | Always | Usually - models are probabilistic |
| Testing | Unit tests | Evaluations over many prompts ([Vally executor](https://github.com/Azure/azure-functions-agents-runtime/blob/main/docs/evaluation.md)) |
| Cost per request | Compute only | Compute plus tokens |
| Handles wording you didn't plan for | No | Yes |

> [!IMPORTANT]
> Neither version verifies who the requester is or whether they're really on call - both trust the request. In production, verify facts in a **tool** (on-call rota, ticket system, Entra ID groups) and let the markdown decide what to do with them.
