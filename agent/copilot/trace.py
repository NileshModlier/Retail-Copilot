import os

from agent.runtime.tools.validate import PII_FIELDS


def redact(value):
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if key in PII_FIELDS or "@" in str(key):
                cleaned[key] = "[redacted]"
            else:
                cleaned[key] = redact(item)
        return cleaned
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str) and "@" in value:
        return "[redacted]"
    return value


class TurnTrace:
    """Records decision history, tool inputs, and tool outputs.

    When RETAIL_COPILOT_MLFLOW=1 and mlflow is installed, each event is also
    written as an MLflow span. Tests use the in-memory events.
    """

    def __init__(self):
        self.events = []

    def record(self, event_type: str, *, inputs=None, outputs=None, **fields):
        event = {
            "event_type": event_type,
            "inputs": redact(inputs),
            "outputs": redact(outputs),
        }
        event.update(redact(fields))
        self.events.append(event)
        self._mlflow(event)

    def _mlflow(self, event: dict) -> None:
        if os.getenv("RETAIL_COPILOT_MLFLOW") != "1":
            return
        try:
            import mlflow
        except ImportError:
            return
        with mlflow.start_span(name=event["event_type"]) as span:
            span.set_inputs(event.get("inputs"))
            span.set_outputs(event.get("outputs"))
