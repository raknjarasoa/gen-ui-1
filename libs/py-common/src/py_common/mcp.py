import json


def unwrap_mcp(response: dict) -> dict:
    """ADK gives MCP results as {"content": [{"type": "text", "text": "<json>"}]}: return the JSON inside."""
    texts = [c.get("text", "") for c in response.get("content") or [] if isinstance(c, dict)]
    if texts and not response.get("isError"):
        try:
            return json.loads("".join(texts))
        except ValueError:
            pass
    return response
