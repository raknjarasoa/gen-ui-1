"""Write the JSON schemas from the Pydantic models. Run after changing a contract, then update contracts.ts."""

import json
from pathlib import Path

from contracts.agent_state import AgentState
from contracts.view_spec import ViewSpec

for name, model in [("agent-state", AgentState), ("view-spec", ViewSpec)]:
    out = Path(__file__).parent / f"{name}.schema.json"
    out.write_text(json.dumps(model.model_json_schema(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out}")
