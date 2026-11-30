"""A2A server: ADK builds the Agent Card (/.well-known/agent-card.json) and the JSON-RPC endpoint."""

import uvicorn
from google.adk.a2a.utils.agent_to_a2a import to_a2a
from py_common import get_logger, settings, setup_logging

from data_agent.agent import root_agent


def main() -> None:
    setup_logging("data-agent")
    get_logger().info(
        "a2a.start", card=f"{settings.data_agent_url}/.well-known/agent-card.json", llm_mode=settings.llm_mode
    )
    port = settings.data_agent_port
    uvicorn.run(to_a2a(root_agent, host="127.0.0.1", port=port), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
