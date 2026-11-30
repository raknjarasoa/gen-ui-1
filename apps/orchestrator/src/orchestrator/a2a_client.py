"""A2A client: how the UI agent delegates to the data agent (Agent Card discovery, then message/send)."""

import time

from a2a.client import create_client
from a2a.helpers.proto_helpers import new_data_part, new_message, new_text_part
from a2a.types import Role, SendMessageRequest, TaskState
from google.protobuf.json_format import MessageToDict
from py_common import get_logger, settings
from py_common.mcp import unwrap_mcp

log = get_logger()


async def ask_data_agent(payload: dict | str, trace_id: str) -> dict:
    """Send a structured query (dict -> DataPart) or a question (str -> TextPart).

    Returns {"data": [DataPart dicts], "text": "...", "tool_results": {tool_name: response}}.
    """
    part = new_text_part(payload) if isinstance(payload, str) else new_data_part(payload)
    request = SendMessageRequest(message=new_message([part], role=Role.ROLE_USER), metadata={"trace_id": trace_id})
    start = time.perf_counter()
    log.info("a2a.send", to="data-agent", kind="question" if isinstance(payload, str) else "query")
    client = await create_client(settings.data_agent_url)  # resolves /.well-known/agent-card.json
    out: dict = {"data": [], "text": "", "tool_results": {}}
    try:
        async for response in client.send_message(request):
            # Final results arrive as artifacts; intermediate steps (the remote agent's tool calls and
            # results) arrive as status_update messages while the task is WORKING.
            parts, final = [], True
            if response.HasField("artifact_update"):
                parts = response.artifact_update.artifact.parts
            elif response.HasField("status_update"):
                parts, final = response.status_update.status.message.parts, False
                if response.status_update.status.state == TaskState.TASK_STATE_FAILED:
                    raise RuntimeError(f"data-agent : tâche en échec {response.status_update.status}")
            elif response.HasField("task") and response.task.status.state == TaskState.TASK_STATE_FAILED:
                raise RuntimeError(f"data-agent : tâche en échec {response.task.status}")
            for p in parts:
                value = MessageToDict(p.data) if p.HasField("data") else None
                if isinstance(value, dict) and {"name", "response"} <= value.keys():
                    out["tool_results"][value["name"]] = unwrap_mcp(value["response"])  # remote tool result
                elif not final:
                    continue  # status text duplicates the final artifact; tool calls ("args") are not needed
                elif p.HasField("text"):
                    out["text"] += p.text
                elif isinstance(value, dict) and "args" not in value:
                    out["data"].append(value)
    finally:
        await client.close()
    log.info(
        "a2a.receive",
        ms=round((time.perf_counter() - start) * 1000),
        data_parts=len(out["data"]),
        text_chars=len(out["text"]),
        tools=list(out["tool_results"]),
    )
    return out
