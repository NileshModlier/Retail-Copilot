"""Databricks Apps entrypoint for the governed copilot.

The app runs as the service principal in deploy/service-principal.yaml.
Identity comes from the app context. A payload cannot grant a role.
"""

import os
import time

from agent.copilot.graph import run_turn
from agent.copilot.planner import RulePlanner
from agent.runtime.monitor import observe_turn, record_human_rating
from agent.runtime.principal import Principal
from agent.runtime.readonly import GuardedReader


class UnconfiguredReader:
    def fetch(self, query):
        raise RuntimeError("The data service is not configured.")


def _principal_from_context(context) -> Principal:
    raw = getattr(context, "principal", None)
    if not isinstance(raw, dict):
        raw = {}
    return Principal(
        role=str(raw.get("role") or ""),
        banner_id=str(raw.get("banner_id") or ""),
        store_ids=tuple(raw.get("store_ids") or ()),
        region_ids=tuple(raw.get("region_ids") or ()),
        department_ids=tuple(raw.get("department_ids") or ()),
    )


async def handle_invocation(payload, context=None) -> dict:
    body = payload if isinstance(payload, dict) else {"text": str(payload or "")}
    if body.get("kind") == "human_rating":
        try:
            return {
                "rating": record_human_rating(
                    trace_id=str(body.get("trace_id") or ""),
                    dimension=str(body.get("dimension") or ""),
                    score=body.get("score"),
                    note=str(body.get("note") or ""),
                )
            }
        except ValueError:
            return {"rating": None, "error": "rating_rejected"}
    started = time.perf_counter()
    result = run_turn(
        principal=_principal_from_context(context),
        user_text=body.get("text") or body.get("input") or "",
        planner=RulePlanner(),
        reader=GuardedReader(UnconfiguredReader()),
        trace_id=getattr(context, "session_id", None) or body.get("trace_id", "trace"),
        turn_id=body.get("turn_id", "turn"),
    )
    result["monitor"] = observe_turn(result, started, time.perf_counter())
    if context is not None:
        await context.emit({"type": "status", "message": result["response"]["type"]})
    return result


def create_app():
    from databricks_agentkit import DurableAgentServer, InvocationContext

    app = DurableAgentServer()

    @app.invoke
    async def invoke(payload, context: InvocationContext) -> dict:
        return await handle_invocation(payload, context)

    return app


def main() -> None:
    import uvicorn

    app = create_app()
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
