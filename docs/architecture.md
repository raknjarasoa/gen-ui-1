# Architecture

L'application d'un côté, les agents de l'autre. L'agent **pilote** l'application : il modifie l'état de ses pages
comme un utilisateur, il ne dessine aucun écran (ADR-008). Parcours de lecture du code : [learn.md](learn.md).

## 1. Qui parle à qui

```mermaid
flowchart LR
  subgraph App["L'application (stand-in de la vôtre)"]
    W["apps/web · 4200<br/>pages Vue / Cockpit · wizard · bibliothèque<br/>LayoutStore · builders AG Grid / Highcharts"]
    API["apps/app-api · 8103<br/>calcul DuckDB · bibliothèque<br/>layouts versionnés"]
  end
  subgraph Agents["Les agents"]
    O["apps/orchestrator · 8100<br/>LlmAgent + 12 outils<br/>copie du state · STATE_DELTA"]
    D["apps/data-agent · 8101<br/>totaux · pnl_explainer"]
    M["apps/mcp-pnl · 8102<br/>façade MCP de app-api"]
  end
  W -- "REST /api : lignes, layouts" --> API
  W -- "AG-UI : message + state" --> O
  O -- "STATE_DELTA · outils C · texte" --> W
  O -- "A2A" --> D
  D -- "MCP" --> M
  M -- "HTTP : totaux, explain" --> API
  O -. "REST : bibliothèque, pages" .-> API
  O -. LLM .-> L[(LLM)]
  D -. LLM .-> L
```

| Service | Rôle | Fichiers d'entrée |
|---|---|---|
| `apps/web` | les pages, le LayoutStore (seul point d'entrée des modifications), le client AG-UI | `layout.store.ts`, `agent.service.ts` |
| `apps/app-api` | le backend de l'app : calcul, bibliothèque, versions de layout | `main.py`, `layouts.py`, `pnl.py` |
| `apps/orchestrator` | l'endpoint AG-UI et l'agent qui pilote | `main.py`, `agent.py`, `agent_state.py` |
| `apps/data-agent` | A2A : totaux sans LLM, explications par un LLM | `agent.py` |
| `apps/mcp-pnl` | la porte MCP des agents vers app-api | `server.py` |
| `libs/contracts` | `WizardModel`, `Presentation`, `AgentState` (Pydantic, schéma, exemple partagé) | `widget.py`, `agent_state.py` |
| `libs/web-widgets` | miroir TypeScript, wizard en fonctions pures, builders | `contracts.ts`, `wizard.ts`, `build-*.ts` |

Règles qui rendent le tout lisible :

- **Un protocole = un rôle.** AG-UI relie le navigateur à l'agent (messages, état, événements), A2A délègue d'agent à
  agent, MCP donne aux agents l'accès au backend, REST sert l'application.
- **Les lignes ne prennent qu'un chemin** : `app-api → widget`. Aucun agent n'est dessus, pas même l'orchestrateur.
  Le LLM voit des totaux, des ids et l'intention des widgets ; la sélection de la grille est lue par du code.
  Prouvé par le test sentinelle (`tests/test_backend_e2e.py`).
- **L'agent écrit la sortie du wizard**, jamais une config AG Grid ou Highcharts : `configFromWizard` la produit,
  côté Angular (ADR-002).
- **L'utilisateur gagne.** Chaque `STATE_DELTA` touche un widget et commence par `test rev` ; une édition manuelle
  pendant le run fait refuser ce delta-là, et l'agent l'apprend au message suivant.
- **Un run à la fois par conversation** (verrou côté orchestrateur) ; côté navigateur, un nouveau message annule le
  run en cours.

## 2. Une requête de bout en bout : « passe en graphique, par trader »

```mermaid
sequenceDiagram
  autonumber
  participant W as Angular (LayoutStore)
  participant O as Orchestrateur
  participant L as LLM (ou replay)
  participant A as app-api
  W->>O: AG-UI POST /agui · message + state (AgentState projeté du store)
  O->>L: message + contexte court (page, nombre de widgets)
  L-->>O: find_widgets("")
  O-->>L: w-1 : titre, display, wizard
  L-->>O: update_widgets(["w-1"], [display→chart, /wizard/groupBy→[trader]])
  Note over O: patch de la copie · validation WidgetState · plus petit patch
  O-->>W: SSE TOOL_CALL_* puis STATE_DELTA [test rev, replace display, replace groupBy/0]
  Note over W: store.applyAgent : configFromWizard, état d'avant gardé (annuler)
  W->>A: POST /api/compute (le gridConfig a changé)
  A-->>W: lignes au grain book × trader
  Note over W: builder Highcharts → graphique par trader
  L-->>O: une phrase
  O-->>W: SSE TEXT_MESSAGE_* · RUN_FINISHED
```

Chaque étape laisse une ligne de log `<protocole>.<action>` avec le même `trace_id` (= `runId` AG-UI), qui passe dans
les métadonnées A2A puis dans l'en-tête `x-trace-id` vers MCP et app-api :

```
[info] agui.run.start    service=orchestrator trace_id=5dc031a6 thread=…
[info] agui.tool_call    service=orchestrator trace_id=5dc031a6 tool=update_widgets
[info] agui.state_delta  service=orchestrator trace_id=5dc031a6 ops=['test /widgets/w-1/rev', …]
[info] a2a.send          service=orchestrator trace_id=5dc031a6 to=data-agent kind=query
[info] mcp.tool          service=mcp-pnl      trace_id=5dc031a6 tool=pnl_totals ms=12
[info] api.request       service=app-api      trace_id=5dc031a6 method=POST path=/api/totals status=200
```

Dans le navigateur, l'inspecteur montre les mêmes étapes : canal `ag-ui` (chaque événement), `state` (chaque delta,
appliqué ou refusé), `action` (chaque outil C exécuté).

## 3. Les flux

| Flux | Ce qui se passe |
|---|---|
| Modifier un widget | `update_widgets` → `agent_state.patch_widget` → `STATE_DELTA` → `store.applyAgent` → le widget rappelle `/api/compute` si son `gridConfig` a changé |
| Ajouter, retirer | `search_library` + `add_widget(ref)` ou `add_widget(wizard)` → `add /widgets/w-…` + `add /order/-` ; `remove_widgets` → `test rev` + `test /order/i` + `remove` |
| Conflit | l'utilisateur bascule w-1 pendant le run : `rev` change, le delta de l'agent échoue sur `test rev`, le store le note dans `conflicts`, l'agent le lit au message suivant |
| Annuler l'action de l'agent | à chaque delta appliqué, le store garde l'état d'avant des widgets touchés ; un clic les restaure tous ; un nouveau run efface cette mémoire |
| Drill, sans agent | clic sur une barre → `drillDown` (filtre + niveau suivant) → `store.edit` : une édition manuelle, aucun serveur d'agent sollicité |
| Citer un chiffre | `get_totals(id)` → A2A → data-agent (sans LLM) → MCP `pnl_totals` → `/api/totals`, au même grain que la grille |
| Expliquer | `explain_pnl` (TextPart, LLM du data-agent) ou `explain_selection` (DataPart, sans LLM) → `add /explain` → waterfall |
| Enregistrer, naviguer, exporter | outils C : le serveur vérifie, le navigateur exécute le même code que le bouton (`store.save`, routeur, export AG Grid) |

## 4. Où vit quoi

```
apps/web                  Angular 21 : pages, LayoutStore, widgets, wizard, bibliothèque, chat, client AG-UI
apps/app-api              FastAPI : calcul PnL (DuckDB), bibliothèque, versions de layout (seed/)
apps/orchestrator         endpoint AG-UI + agent ADK qui pilote (outils, copie du state, STATE_DELTA)
apps/data-agent           serveur A2A (ADK to_a2a) : totaux sans LLM + explainer LLM
apps/mcp-pnl              serveur MCP : façade HTTP de app-api (totaux, explain, semantic layer)
libs/contracts            WizardModel, Presentation, AgentState (Pydantic) + schéma JSON + exemple partagé
libs/web-widgets          miroir TS des contrats, wizard.ts, builders AG Grid / Highcharts, formats
libs/py-common            config, logs structlog, fabrique de modèle LLM
libs/extras/py-replay     bonus : LLM de replay / record
libs/extras/web-inspector bonus : inspecteur de protocole
data/                     fixture (210 EUR) et générateur du jeu de démo
tests/                    E2E backend (4 services réels, replay)
```
