# Apprendre l'UI agentique en lisant le code

Le projet montre comment un agent **pilote une application existante** : il ne dessine pas d'écran, il modifie
l'état des vues et des cockpits, comme un utilisateur. Ce parcours lit les fichiers dans l'ordre d'une requête.
Plan complet : [plan-v5.html](plan-v5.html).

## Le parcours

| # | Fichier | Ce qu'il apprend |
|---|---|---|
| 1 | `libs/contracts/src/contracts/widget.py` | ce que l'agent a le droit d'écrire : `WizardModel`, `Presentation` |
| 2 | `libs/contracts/src/contracts/agent_state.py` | ce que l'agent voit : `AgentState`, `WidgetState`, `rev` |
| 3 | `libs/web-widgets/src/wizard.ts` | intention ⇄ config sauvegardée : `configFromWizard`, `wizardFromConfig` |
| … | | (store, AG-UI, outils : étapes 3 à 5 du plan) |
| 9 | `apps/orchestrator/src/orchestrator/a2a_client.py` → `apps/data-agent/src/data_agent/agent.py` | A2A : l'orchestrateur délègue les totaux et les explications |
| 10 | `apps/mcp-pnl/src/mcp_pnl/server.py` → `apps/app-api/src/app_api/main.py` | MCP, porte des agents vers le backend ; puis le backend lui-même |

## 1 · Les contrats

L'agent écrit **exactement ce que le wizard de l'application produit** : un `WizardModel` (type, source, mesures,
regroupement, filtres, type de graphique, titre). Il n'écrit jamais de config AG Grid ou Highcharts.
Un widget qu'il crée est donc identique à un widget créé à la main.

Ce qui n'a pas d'écran dans l'app (tooltips, axes, légende, formats) passe par `Presentation` : des options
**nommées** (`"format": "keur"`), jamais du code. Le navigateur traduit chaque nom en fonction.

Pydantic est la source. `libs/contracts/export_schema.py` exporte le schéma JSON, et le même exemple
(`agent-state.example.json`) est vérifié par les deux suites :

```bash
uv run pytest libs/contracts              # chaque règle de validation a son test
npx vitest run --root libs/web-widgets    # contracts.spec.ts : mêmes champs, mêmes valeurs, aller-retour du wizard
```

Les mêmes noms partout : `WizardModel`, `Presentation`, `WidgetState`, `AgentState`, `rev`, en Python
comme en TypeScript (`libs/web-widgets/src/contracts.ts`). `WidgetConfig` n'existe qu'en TypeScript : c'est la
forme interne de l'app (une partie visuelle + le `gridConfig` lu par l'API de calcul).

Règle de sérialisation : Python envoie toujours `model_dump(mode="json", exclude_none=True)`.
Absent = valeur par défaut, comme dans la config de l'app.

## 2 · Le backend et sa porte MCP

`apps/app-api` joue le rôle du backend de votre application (port 8103) : il calcule le PnL (`pnl.py`, DuckDB),
sert la bibliothèque de widgets et les versions de layout (`layouts.py`, en mémoire). Le navigateur l'appelle en
REST sous `/api/*` (proxy Angular).

Les **lignes ne prennent qu'un chemin** : `POST /api/compute` → widget. Aucun agent ne les voit.

`apps/mcp-pnl` est la **porte des agents** vers ce backend : trois outils MCP (`semantic_layer`, `pnl_totals`,
`pnl_explain`), chacun un appel HTTP à une route agrégée. Il ne calcule rien. C'est le montage réaliste chez vous :
le backend existe, on lui ajoute une façade MCP. `tests/test_backend_e2e.py::test_mcp_is_a_facade_of_app_api`
vérifie que la fixture donne 210 EUR par les deux chemins.

`/api/totals` calcule au même grain que `/api/compute` (book × trader, après le regroupement du widget) : l'agent
cite au centime le total que la grille affiche.

Un appel d'outil laisse une ligne par service, avec le même `trace_id` (= `runId` AG-UI) :

```
[info] a2a.send      service=orchestrator trace_id=r_1c2d to=data-agent kind=query
[info] a2a.task      service=data-agent   trace_id=r_1c2d path='compute (sans LLM)'
[info] mcp.tool      service=mcp-pnl      trace_id=r_1c2d tool=pnl_totals ms=12
[info] api.request   service=app-api      trace_id=r_1c2d method=POST path=/api/totals status=200 ms=9
```
