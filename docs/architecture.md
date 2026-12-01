# Architecture cible

## 1. Qui parle à qui

```mermaid
flowchart LR
  subgraph Browser["Navigateur · apps/web (Angular 21)"]
    CHAT[Chat] --> AGS[AgentService<br/>@ag-ui/client]
    AGS --> R[A2uiRendererService<br/>@a2ui/angular v0.9]
    R --> CAT["Catalogue PnL<br/>Text · Column · Kpi · PnlChart · PnlGrid · Waterfall"]
    CAT --> B["Builders déterministes<br/>ViewSpec → AG Grid / Highcharts"]
    INS[Inspecteur<br/>libs/extras]:::extra
  end
  subgraph Orchestrator["apps/orchestrator :8100"]
    EP["main.py<br/>endpoint AG-UI"] --> UA["agent.py<br/>ADK LlmAgent ui_agent"]
    UA --> T["tools : show_pnl · patch_view<br/>explain_pnl · explain_selection · export_csv"]
    T --> S["surfaces.py<br/>ViewSpec par conversation"]
    S --> RD["render.py<br/>ViewSpec + données → A2UI"]
  end
  subgraph Data["apps/data-agent :8101"]
    DA["PnlDataAgent (ADK BaseAgent)"] -->|DataPart| DET["calcul : sans LLM"]
    DA -->|question texte| EXP["pnl_explainer<br/>ADK LlmAgent"]
  end
  subgraph MCP["apps/mcp-pnl :8102"]
    TOOLS["semantic_layer · compute_pnl · pnl_explain"] --> DB[(DuckDB<br/>data/*.csv)]
  end
  AGS -- "AG-UI POST /agui → SSE" --> EP
  EP -- "CUSTOM a2ui" --> AGS
  S -- "A2A DataPart (requête)" --> DA
  T -- "A2A TextPart (question)" --> DA
  DET -- MCP --> TOOLS
  EXP -- "MCP (outils agrégés seulement)" --> TOOLS
  classDef extra stroke-dasharray: 5 5
```

Règles qui rendent le tout lisible :

- **Un protocole = un rôle.** AG-UI transporte, A2UI décrit l'écran, A2A délègue, MCP donne accès aux données.
- **Seul l'orchestrateur parle « UI ».** Le data-agent renvoie des chiffres, jamais d'A2UI.
- **Le LLM écrit une intention (ViewSpec), du code écrit la config.** Les fonctions AG Grid (formatters) restent
  dans le navigateur.
- **Les lignes ne passent jamais par un LLM.** Elles voyagent MCP → A2A (DataPart) → A2UI (data model).
  Le LLM ne voit que des totaux, et la sélection de la grille reste dans le state AG-UI. Prouvé par le test
  sentinelle. Il voit en revanche l'intention : le ViewSpec, y compris les filtres que l'utilisateur a choisis.
- **Un run à la fois par conversation.** Un verrou par thread côté orchestrateur, et seul le dernier run met à
  jour l'écran côté navigateur : le dernier clic gagne.

## 2. Une requête de bout en bout

```mermaid
sequenceDiagram
  autonumber
  participant W as Angular
  participant O as Orchestrator
  participant L as LLM (ou replay)
  participant D as Data agent
  participant M as MCP PnL
  W->>O: AG-UI RunAgentInput « PnL d'hier par desk »
  O->>L: question + schéma ViewSpec (tool show_pnl)
  L-->>O: show_pnl(spec)
  O->>D: A2A message/send · DataPart {measures, dimensions, filters}
  D->>M: compute_pnl (sans LLM)
  M-->>D: lignes + totaux + méta
  D-->>O: artifact A2A (DataPart)
  O-->>W: SSE CUSTOM a2ui : createSurface, updateComponents, updateDataModel
  O->>L: résumé (totaux seulement)
  L-->>O: phrase de réponse
  O-->>W: SSE TEXT_MESSAGE_*
  Note over W: Builders → KPI · Highcharts · AG Grid
  W->>O: clic sur une barre → forwardedProps.a2uiAction drill
  O->>D: A2A (filtre + regroupement suivant), aucun appel LLM
  O-->>W: CUSTOM a2ui : updateDataModel (racine)
```

Chaque flèche produit une ligne de log `<protocole>.<action>` avec le même `trace_id` (= `runId` AG-UI) :

```
20:15:43 [info] agui.run.start   service=orchestrator trace_id=bbd1d250 thread=…
20:15:43 [info] a2a.send         service=orchestrator trace_id=bbd1d250 to=data-agent kind=query
20:15:43 [info] a2a.task         service=data-agent   trace_id=bbd1d250 path='compute (sans LLM)'
20:15:43 [info] mcp.tool         service=mcp-pnl      trace_id=bbd1d250 tool=compute_pnl rows=24 ms=24
20:15:43 [info] a2ui.emit        service=orchestrator trace_id=bbd1d250 messages=3
```

Le `trace_id` passe dans les métadonnées A2A (`SendMessageRequest.metadata`) puis dans l'en-tête HTTP
`x-trace-id` vers MCP. `LOG_FORMAT=json` donne les mêmes lignes en JSON.

## 3. Du ViewSpec à l'écran (qui porte le GridConfig)

```mermaid
flowchart LR
  SL["Data agent / MCP<br/>semantic layer : mesures, dims, libellés"] --> LLM["UI agent (LLM)<br/>écrit ou patche le ViewSpec"]
  LLM --> V["Validation Pydantic<br/>libs/catalog"]
  V -- "erreur → renvoyée au LLM" --> LLM
  V -- "A2UI data model /view" --> BLD["Builder Angular<br/>build-grid-options.ts · build-chart-options.ts"]
  SL -- "méta : libellés, devise" --> BLD
  BLD --> G[AG Grid Enterprise]
  BLD --> H[Highcharts]
```

```json
{ "views": ["kpi", "chart", "grid"], "measures": ["pnl_daily"], "groupBy": ["desk"],
  "filters": { "desk": ["Equity Derivatives"] }, "chart": { "type": "column", "x": "desk", "y": "pnl_daily" } }
```

Exemple partagé et testé des deux côtés : `libs/catalog/view-spec.example.json`. Schéma JSON :
`libs/catalog/view-spec.schema.json` (exporté depuis Pydantic). Variante « builder côté back » : ADR-003.

## 4. Snapshot puis patch

| Changement | Messages A2UI | Exemple |
|---|---|---|
| Premier écran | `createSurface` + `updateComponents` + `updateDataModel` | « PnL d'hier par desk » |
| Données ou vue | **un seul** `updateDataModel` à la racine : vue + lignes + totaux | filtre, regroupement, mesure |
| Vues affichées (`views`) | `updateComponents` (mêmes ids) + `updateDataModel` | « tableau seul » |
| Nouvel écran | `createSurface` | PnL explain (`surfaceId: explain`) |

Le LLM modifie la vue avec `patch_view([...])` (JSON Patch RFC 6902). Le serveur applique le patch au ViewSpec de
**cette** conversation, valide le ViewSpec complet (mesures uniques, champs connus), recalcule une fois, puis publie.
Côté navigateur, une nouvelle action annule le run en cours (`abortRun`) : le dernier clic gagne.
Les totaux sont la somme des lignes arrondies au centime : KPI, grille et graphique tombent toujours juste.
Une ligne sans cours sur la période (jour, MTD ou YTD) est listée avec sa date et rend le total partiel.

## 5. Où vit quoi

```
apps/web                 Angular 21 : chat, surfaces A2UI, client AG-UI
apps/orchestrator        endpoint AG-UI + agent UI (ADK) + rendu A2UI
apps/data-agent          serveur A2A (ADK to_a2a) : calcul déterministe + explainer LLM
apps/mcp-pnl             serveur MCP (FastMCP/MCPServer) + calcul PnL DuckDB
libs/catalog             ViewSpec (Pydantic) + schéma JSON + exemple partagé
libs/web-genui           composants du catalogue + builders AG Grid / Highcharts
libs/py-common           config, logs structlog, fabrique de modèle LLM
libs/extras/py-replay    bonus : LLM de replay / record
libs/extras/web-inspector bonus : inspecteur de protocole
data/                    fixture (210 EUR) et générateur du jeu de démo
tests/                   E2E backend (3 services réels, replay)
```
