"""Write view-spec.schema.json from the Pydantic model (run after changing ViewSpec)."""

import json
from pathlib import Path

from pnl_catalog import ViewSpec

out = Path(__file__).parent / "view-spec.schema.json"
out.write_text(json.dumps(ViewSpec.model_json_schema(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"wrote {out}")
