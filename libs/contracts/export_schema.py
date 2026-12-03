"""Write agent-state.schema.json from the Pydantic models. Run after changing a contract, then update contracts.ts."""

import json
from pathlib import Path

from contracts.agent_state import AgentState

out = Path(__file__).parent / "agent-state.schema.json"
out.write_text(json.dumps(AgentState.model_json_schema(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"wrote {out}")
