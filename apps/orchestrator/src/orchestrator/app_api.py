"""What the agent reads of the app's own metadata, over REST: the widget library and the pages. No rows here:
the PnL figures go through A2A -> data agent -> MCP. Called by the tools in agent.py.
"""

import httpx
from py_common import settings


async def get(path: str, trace_id: str):
    async with httpx.AsyncClient(base_url=settings.app_api_url, headers={"x-trace-id": trace_id}) as http:
        response = await http.get(f"/api{path}")
    response.raise_for_status()
    return response.json()


def wizard_from_config(config: dict) -> dict:
    """A library entry (the app's WidgetConfig) as the agent writes a widget. Mirror of wizardFromConfig in
    libs/web-widgets/src/wizard.ts, kept to this field mapping: the app's conversion code stays in the browser."""
    visual, grid = config["visual"], config["gridConfig"]
    wizard = {**grid, "type": visual["type"], "chartType": visual["chartType"], "title": config["title"]}
    return {"display": visual["display"], "wizard": wizard, "presentation": visual["presentation"]}
