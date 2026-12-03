"""The UI agent: it drives the app like a user. It never draws a screen and never sees a PnL row.

Tools, by channel (docs/plan-v5.html, section 5):
  read   find_widgets, search_library                          -> the run's AgentState copy, the app's library
  A2A    get_totals                                            -> data agent -> MCP -> app-api (totals only)
  B      add_widget, update_widgets, remove_widgets, explain_*  -> agent_state.py queues STATE_DELTA events
  C      open_page, open_widget_wizard, save_layout, export_csv -> browser_tools.py, run by the browser
"""

import datetime as dt
from pathlib import Path
from typing import Any, Literal

from google.adk.agents import LlmAgent
from google.adk.tools import ToolContext
from py_common.llm import make_model
from pydantic import BaseModel

from orchestrator import agent_state, app_api
from orchestrator.a2a_client import ask_data_agent
from orchestrator.browser_tools import export_csv, open_page, open_widget_wizard, save_layout

CASSETTES = Path(__file__).resolve().parents[2] / "cassettes"


class PatchOp(BaseModel):
    """One RFC 6902 operation on a widget: path under /display, /wizard or /presentation."""

    op: Literal["add", "remove", "replace"]
    path: str
    value: Any = None


def fr_date(iso: str) -> str:
    return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")


def find_widgets(query: str, tool_context: ToolContext) -> dict:
    """Cherche les widgets de la page par un mot (titre, mesure, regroupement, filtre) ; query vide = tous.
    Renvoie au plus 20 widgets : id, titre, display et wizard (l'intention modifiable)."""
    widgets = agent_state.run_of(tool_context).state["widgets"]
    found = [
        {"id": i, "titre": w["wizard"].get("title"), "display": w["display"], "wizard": w["wizard"]}
        for i, w in widgets.items()
        if query.lower().strip() in str(w).lower()
    ]
    return {"widgets": found[:20], "total": len(found)}


async def search_library(query: str, tool_context: ToolContext) -> dict:
    """Cherche dans la bibliothèque de widgets de l'application. Renvoie au plus 10 entrées : ref, titre."""
    entries = await app_api.get("/library", agent_state.run_of(tool_context).trace_id)
    q = query.lower().strip()
    return {"entrées": [{"ref": e["ref"], "titre": e["title"]} for e in entries if q in e["title"].lower()][:10]}


async def get_totals(id: str, tool_context: ToolContext) -> dict:
    """Totaux du widget `id` (le seul moyen de citer un chiffre) : un total par mesure, la séance, les lignes sans
    cours (qui rendent le total partiel)."""
    run = agent_state.run_of(tool_context)
    if id not in run.state["widgets"]:
        return {"erreur": f"widget inconnu : {id}"}
    w = run.state["widgets"][id]["wizard"]
    query = {"measures": w["measures"], "group_by": w["groupBy"], "filters": w["filters"], "as_of": w.get("asOf")}
    data = (await ask_data_agent(query, run.trace_id))["data"][0]
    if "erreur" in data:
        return data
    return {"séance": fr_date(data["as_of"]), "totaux": data["totals"], "lignes_sans_cours": data["missing"]}


async def add_widget(tool_context: ToolContext, ref: str | None = None, wizard: dict | None = None) -> dict:
    """Ajoute un widget : ref d'une entrée de search_library, sinon wizard = {type: chart|table, measures,
    groupBy, filters, asOf, chartType: column|bar|line|pie, title}. Renvoie l'id créé."""
    run = agent_state.run_of(tool_context)
    if ref:
        entries = await app_api.get("/library", run.trace_id)
        entry = next((e for e in entries if e["ref"] == ref), None)
        if entry is None:
            return {"erreur": f"ref inconnue : {ref}, utiliser search_library"}
        widget = app_api.wizard_from_config(entry["config"])
    elif wizard:
        widget = {"display": "grid" if wizard.get("type") == "table" else "chart", "wizard": wizard}
    else:
        return {"erreur": "donner ref ou wizard"}
    try:
        return {"id": agent_state.add_widget(run, widget)}
    except ValueError as exc:
        return {"erreur": str(exc)}


def update_widgets(ids: list[str], ops: list[PatchOp], tool_context: ToolContext) -> dict:
    """Applique les mêmes opérations JSON Patch à chaque widget de ids. Chemins : /display (chart|grid),
    /wizard/... (measures, groupBy, filters, asOf, chartType, title), /presentation/... (tooltip.lines
    [{field, format}], yAxis {title, format, min, max}, xAxis {title, sort}, legend, dataLabels, grid {format,
    pinned}). Formats : eur, keur, meur, compact."""
    run, done, errors = agent_state.run_of(tool_context), [], []
    for widget_id in ids:
        try:
            agent_state.patch_widget(run, widget_id, [op.model_dump() for op in ops])
            done.append(widget_id)
        except ValueError as exc:  # back to the LLM, which corrects its call; the other widgets still apply
            errors.append(str(exc))
    return {"modifiés": done, **({"erreur": " | ".join(errors)} if errors else {})}


def remove_widgets(ids: list[str], tool_context: ToolContext) -> dict:
    """Retire des widgets de la page (sans demander confirmation : l'utilisateur peut annuler)."""
    try:
        agent_state.remove_widgets(agent_state.run_of(tool_context), ids)
    except ValueError as exc:
        return {"erreur": str(exc)}
    return {"retirés": ids}


async def explain_pnl(question: str, tool_context: ToolContext) -> dict:
    """Pose une question d'explication au data-agent (ex. « pourquoi EQD-PAR-03 perd 2 M ? ») et affiche le
    waterfall des facteurs."""
    run = agent_state.run_of(tool_context)
    reply = await ask_data_agent(question, run.trace_id)
    explain = reply["tool_results"].get("pnl_explain")
    if explain and "factors" in explain:
        title = f"PnL explain · {explain['book']} · {fr_date(explain['as_of'])}"
        agent_state.set_explain(run, {"title": title, "total": explain["total"], "factors": explain["factors"]})
    return {"explication": reply["text"], "facteurs": (explain or {}).get("factors")}


async def explain_selection(tool_context: ToolContext) -> dict:
    """Explique le PnL des lignes sélectionnées dans une grille, à la dernière séance (waterfall des facteurs).
    Le serveur connaît la sélection : aucun argument."""
    run = agent_state.run_of(tool_context)
    lines = run.state["selection"]
    if not lines:
        return {"erreur": "aucune ligne sélectionnée dans une grille"}
    explain = (await ask_data_agent({"explain": {"lines": lines, "as_of": None}}, run.trace_id))["data"][0]
    if "erreur" in explain:
        return explain
    # Counts, totals and factors only: the selected book and trader names stay out of the LLM and the state.
    title = f"PnL explain · {len(lines)} ligne(s) sélectionnée(s) · {fr_date(explain['as_of'])}"
    agent_state.set_explain(run, {"title": title, "total": explain["total"], "factors": explain["factors"]})
    return {
        "lignes": len(lines),
        "séance": fr_date(explain["as_of"]),
        "total": explain["total"],
        "facteurs": {f["factor"]: f["pnl"] for f in explain["factors"]},
        "lignes_sans_cours": explain["missing_lines"],
    }


ui_agent = LlmAgent(
    name="ui_agent",
    model=make_model(CASSETTES / "ui_agent.json"),
    description="Pilote une application de reporting PnL à la place de l'utilisateur.",
    instruction="""Tu pilotes une application de reporting PnL (montants en EUR). Tu ne calcules jamais de chiffres.
- Trouver un widget : find_widgets. Le modifier : update_widgets (chemins /display, /wizard/..., /presentation/...).
- Ajouter : search_library puis add_widget(ref) ; sinon add_widget(wizard). Retirer : remove_widgets, sans demander
  confirmation.
- Citer un chiffre : get_totals. Expliquer : explain_pnl, ou explain_selection pour « ma sélection ».
- Naviguer, ouvrir le wizard, exporter : open_page, open_widget_wizard, export_csv. save_layout seulement si
  l'utilisateur demande explicitement d'enregistrer.
- Si le contexte cite des widgets modifiés à la main : dis qu'ils n'ont pas été touchés.
Si un outil renvoie une erreur, corrige l'appel une seule fois, sinon explique le problème.
Réponds en une ou deux phrases en français, en reprenant seulement les montants renvoyés par les outils.""",
    tools=[
        find_widgets,
        search_library,
        get_totals,
        add_widget,
        update_widgets,
        remove_widgets,
        explain_pnl,
        explain_selection,
        open_page,
        open_widget_wizard,
        save_layout,
        export_csv,
    ],
)
