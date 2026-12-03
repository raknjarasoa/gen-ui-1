"""The UI agent: turns a question into a ViewSpec (or a patch of the current one). It never sees PnL rows."""

from pathlib import Path
from typing import Any, Literal

from contracts.view_spec import ViewSpec, apply_patch
from google.adk.agents import LlmAgent
from google.adk.tools import ToolContext
from py_common import get_logger
from py_common.llm import make_model
from pydantic import BaseModel

from orchestrator import render, surfaces
from orchestrator.a2a_client import ask_data_agent

log = get_logger()
CASSETTES = Path(__file__).resolve().parents[2] / "cassettes"


class PatchOp(BaseModel):
    """One RFC 6902 JSON Patch operation on the current ViewSpec."""

    op: Literal["add", "remove", "replace"]
    path: str
    value: Any = None


async def show_pnl(spec: ViewSpec, tool_context: ToolContext) -> dict:
    """Affiche une NOUVELLE vue PnL (KPI, graphique, grille). Utiliser pour toute question qui demande des chiffres.
    spec.views choisit les vues : ["grid"] pour « tableau seul ».
    spec.asOf seulement pour une date donnée explicitement (ex. 26/11/2026). « hier », « du jour » ou aucune date
    désignent la dernière séance close : laisser asOf absent, même si une vue précédente affiche une date."""
    return await surfaces.show(tool_context.session.id, spec)


async def patch_view(ops: list[PatchOp], tool_context: ToolContext) -> dict:
    """Modifie la vue affichée avec un JSON Patch (RFC 6902) sur le ViewSpec courant, par exemple
    [{"op":"replace","path":"/groupBy","value":["trader"]}, {"op":"add","path":"/measures/-","value":"pnl_mtd"}]."""
    current = surfaces.THREADS[tool_context.session.id].view
    if current is None:
        return {"erreur": "aucune vue affichée : utiliser show_pnl d'abord"}
    try:
        view = apply_patch(current, [op.model_dump() for op in ops])
    except ValueError as exc:  # sent back to the LLM so it can correct itself (one retry, see instruction)
        log.warning("agent.patch.rejected", error=str(exc))
        return {"erreur": f"patch refusé : {exc}"}
    return await surfaces.show(tool_context.session.id, view)


async def explain_pnl(question: str, tool_context: ToolContext) -> dict:
    """Pose une question d'explication au data-agent (ex. « pourquoi EQD-PAR-03 perd 2 M ? »).
    Affiche le waterfall des facteurs et renvoie l'explication."""
    reply = await ask_data_agent(question, surfaces.current_trace.get())
    explain = reply["tool_results"].get("pnl_explain")
    if explain and "factors" in explain:
        surfaces.show_explain(tool_context.session.id, explain)
    return {"explication": reply["text"], "facteurs": (explain or {}).get("factors")}


async def explain_selection(tool_context: ToolContext) -> dict:
    """Explique le PnL des lignes sélectionnées dans la grille, à la séance affichée (waterfall des facteurs).
    Le serveur connaît la sélection : aucun argument."""
    thread = surfaces.THREADS[tool_context.session.id]
    if not thread.selection:
        return {"erreur": "aucune ligne sélectionnée dans la grille"}
    reply = await ask_data_agent(
        {"explain": {"lines": thread.selection, "as_of": thread.as_of}}, surfaces.current_trace.get()
    )
    explain = reply["data"][0]
    if "erreur" in explain:
        return {"erreur": explain["erreur"]}
    surfaces.show_explain(tool_context.session.id, explain)
    # Totals and factors only: the selected book/trader names stay out of the LLM context.
    return {
        "lignes": len(thread.selection),
        "date": render.fr_date(explain["as_of"]),
        "total": explain["total"],
        "facteurs": {f["factor"]: f["pnl"] for f in explain["factors"]},
        "lignes_sans_cours": explain["missing_lines"],
    }


def export_csv(tool_context: ToolContext) -> dict:
    """Exporte la grille affichée en CSV (exécuté par le navigateur, avec les filtres et colonnes visibles)."""
    view = surfaces.THREADS[tool_context.session.id].view
    if view is None or "grid" not in view.views:
        return {"erreur": "aucune grille affichée, rien à exporter"}
    return {"status": "export lancé dans le navigateur"}


ui_agent = LlmAgent(
    name="ui_agent",
    model=make_model(CASSETTES / "ui_agent.json"),
    description="Construit l'interface PnL à partir des questions de l'utilisateur.",
    instruction="""Tu pilotes un cockpit PnL (montants en EUR). Tu ne calcules jamais de chiffres toi-même.
- Question qui demande des chiffres : appelle show_pnl avec un ViewSpec. Ne renseigne asOf que pour une date
  explicite : « hier », « aujourd'hui » ou aucune date = dernière séance disponible, donc asOf absent.
- Modification de la vue affichée (regrouper, filtrer, ajouter une mesure ou une vue) : appelle patch_view.
- Question « pourquoi » / explication d'une perte : appelle explain_pnl.
- Explication des lignes sélectionnées dans la grille (« ma sélection », « ces lignes ») : appelle
  explain_selection, et seulement dans ce cas.
- Demande d'export : appelle export_csv.
Si un outil renvoie une erreur, corrige l'appel une seule fois, sinon explique le problème.
Ensuite réponds en une ou deux phrases en français, en reprenant uniquement les montants renvoyés par les outils.""",
    tools=[show_pnl, patch_view, explain_pnl, explain_selection, export_csv],
)
