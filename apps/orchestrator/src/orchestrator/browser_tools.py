"""C tools: the server checks the arguments, the browser runs the action (agent.service.ts, on TOOL_CALL_RESULT).
Their result does not come back to the LLM: only the browser can navigate, open the wizard, save or export.
The full AG-UI frontend tools (declared in RunAgentInput.tools, result sent back) are explained in docs/learn.md.
"""

from typing import Literal

from contracts.widget import WizardModel
from google.adk.tools import ToolContext
from pydantic import ValidationError

from orchestrator import agent_state, app_api

ASKED = {"status": "demandé au navigateur"}


async def open_page(kind: Literal["vue", "cockpit"], id: str, tool_context: ToolContext) -> dict:
    """Ouvre une page de l'application dans le navigateur (ex. cockpit stress, vue pnl-desk)."""
    pages = await app_api.get("/layouts", agent_state.run_of(tool_context).trace_id)
    if not any(p["kind"] == kind and p["id"] == id for p in pages):
        return {"erreur": f"page inconnue : {kind}/{id}. Pages : {[f'{p["kind"]}/{p["id"]}' for p in pages]}"}
    return ASKED


def open_widget_wizard(tool_context: ToolContext, id: str | None = None, wizard: dict | None = None) -> dict:
    """Ouvre le wizard dans le navigateur : sur le widget id, ou pré-rempli avec wizard, pour que l'utilisateur
    termine lui-même."""
    if id and id not in agent_state.run_of(tool_context).state["widgets"]:
        return {"erreur": f"widget inconnu : {id}"}
    try:
        WizardModel.model_validate(wizard or {"type": "chart", "measures": ["pnl_daily"], "groupBy": ["desk"]})
    except ValidationError as exc:
        return {"erreur": agent_state.error(exc)}
    return ASKED


def save_layout(name: str, tool_context: ToolContext) -> dict:
    """Enregistre une version du layout de la page sous ce nom. Seulement sur demande explicite de l'utilisateur."""
    return ASKED


def export_csv(id: str, tool_context: ToolContext) -> dict:
    """Exporte en CSV la grille du widget id (exécuté par le navigateur, avec les filtres et colonnes visibles)."""
    widget = agent_state.run_of(tool_context).state["widgets"].get(id)
    if widget is None or widget["display"] != "grid":
        return {"erreur": f"{id} n'est pas affiché en grille : le passer en grille d'abord (update_widgets)"}
    return ASKED
