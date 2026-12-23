import re

_BANNED = re.compile(
    r"(?i)\b(insert|update|delete|merge|drop|alter|grant|revoke|truncate|copy|optimize)\b"
    r"|;|retail\.bronze|customer_id|review_comment"
)


def assert_single_select(statement: str) -> str:
    """The warehouse path accepts one read. A second statement or a write is rejected."""
    text = (statement or "").strip()
    if not text.upper().startswith("SELECT") or _BANNED.search(text):
        raise PermissionError("The runtime accepts one read-only SELECT.")
    return text


class GuardedReader:
    """Checks the statement, then forwards it. The inner reader still has to be configured."""

    def __init__(self, inner):
        self.inner = inner

    def fetch(self, query: dict):
        assert_single_select(query["statement"])
        return self.inner.fetch(query)
