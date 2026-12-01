# Les concepts, un par un

Chaque section : ce que c'est, en une phrase, puis où le voir dans le code.

## Generative UI

L'agent ne répond pas par du texte mais par une interface construite à partir de composants connus.
Trois niveaux existent : **statique** (un tool affiche un composant pré-codé), **déclaratif** (l'agent envoie un JSON
de composants du catalogue : A2UI, utilisé ici) et **ouvert** (l'agent envoie du HTML exécuté dans un iframe :
MCP Apps, non utilisé, voir ADR-004).

## AG-UI : agent ↔ navigateur

Un `POST /agui` avec un `RunAgentInput` (thread, run, messages, contexte), puis un flux SSE d'événements :
`RUN_STARTED`, `TOOL_CALL_START/ARGS/END/RESULT`, `TEXT_MESSAGE_*`, `CUSTOM`, `RUN_FINISHED` ou `RUN_ERROR`.

- Serveur écrit à la main pour que chaque événement soit visible : `apps/orchestrator/src/orchestrator/main.py`.
- Client : `HttpAgent` de `@ag-ui/client`, dans `apps/web/src/app/agent.service.ts`.
- Le navigateur envoie dans le **state** AG-UI ce qu'il est seul à connaître (lignes sélectionnées). Le code de
  l'orchestrateur le lit ; le LLM apprend seulement combien de lignes sont sélectionnées. Le **contexte** AG-UI,
  lui, est destiné au LLM.

## A2UI : la description de l'écran

Quatre messages v0.9.1 : `createSurface`, `updateComponents` (composants identifiés par `id`, liste à plat),
`updateDataModel` (données à un chemin JSON Pointer), `deleteSurface`. Les composants se lient aux données avec
`{"path": "/rows"}` : les données ne sont jamais copiées dans les props.

- Production : `apps/orchestrator/src/orchestrator/render.py` (fonctions pures, testées).
- Transport : événement AG-UI `CUSTOM` nommé `a2ui` (hors du contexte du LLM, voir ADR-006).
- Rendu : `<a2ui-v09-surface>` de `@a2ui/angular`, dans `apps/web/src/app/app.html`.
- Action utilisateur : un clic sur une barre appelle `surface.dispatchAction(...)`, l'`actionHandler`
  la renvoie à l'orchestrateur (`forwardedProps.a2uiAction`), qui la traite sans LLM.

## Catalogue

La liste blanche des composants qu'un agent peut afficher, avec le schéma de leurs props (zod). Ce qui n'est pas
au catalogue est rejeté par le renderer : l'agent ne peut jamais injecter de HTML.

- `libs/web-genui/src/catalog.ts` : catalogue de base A2UI (Column, Text…) + `Kpi`, `PnlChart`, `PnlGrid`,
  `Waterfall`.
- Côté agent, le catalogue se traduit par le schéma du tool `show_pnl` : le ViewSpec.

## ViewSpec et builders

Le ViewSpec est la petite intention que le LLM écrit (vues, mesures, regroupement, filtres, graphique).
Un builder déterministe la transforme en options AG Grid et Highcharts. Raisons : un GridConfig réel fait des
centaines de lignes et contient des fonctions, et un modèle on-prem se trompe moins sur un schéma court.

- Modèle et validation : `libs/catalog/src/pnl_catalog/view_spec.py` (`apply_patch` pour le JSON Patch).
- Builders : `libs/web-genui/src/build-grid-options.ts`, `build-chart-options.ts` (testés avec vitest).

## A2A : agent ↔ agent

L'orchestrateur découvre le data-agent par son Agent Card (`/.well-known/agent-card.json`) puis lui envoie un
message. Une requête de calcul ou l'explication d'une sélection part en **DataPart** (JSON structuré, sans LLM),
une question en **TextPart**.

- Serveur : `to_a2a(root_agent)` d'ADK, `apps/data-agent/src/data_agent/main.py`.
- Client : `a2a-sdk`, `apps/orchestrator/src/orchestrator/a2a_client.py`. Les résultats d'outils intermédiaires
  arrivent dans les `status_update`, le résultat final dans les `artifact_update`.

## MCP : agent ↔ outils

Des outils **métier** (`semantic_layer`, `compute_pnl`, `pnl_explain`), jamais de SQL libre : un LLM ne peut pas
écrire une jointure fausse sur des chiffres financiers.

- Serveur : `apps/mcp-pnl/src/mcp_pnl/server.py`, calcul : `pnl.py` (DuckDB).
- Clients : le chemin déterministe du data-agent (`mcp.Client`) et l'explainer LLM (`McpToolset`, filtré
  sur les outils agrégés).

## Agents (Google ADK) et LLM

- `ui_agent` (orchestrateur) : choisit et modifie la vue. `pnl_explainer` (data-agent) : explique une perte.
- `explain_selection` explique exactement les lignes (book, trader) sélectionnées, à la séance affichée : la
  sélection va du state AG-UI au data-agent sans passer par le LLM.
- `PnlDataAgent` est un `BaseAgent` sans LLM pour les calculs (ADR-007).
- Le modèle vient de `libs/py-common/src/py_common/llm.py` : `LiteLlm("openai/<modèle>")` pour toute API
  compatible OpenAI, ou le replay.
- Un agent est un objet Python pur (`agent.py`) ; FastAPI n'est qu'un adaptateur (`main.py`).

## Browser tools

Des outils que l'agent appelle mais que le navigateur exécute, parce que lui seul sait ou peut le faire.
Ici `export_csv` : l'orchestrateur déclare le tool et vérifie qu'une grille est affichée, le navigateur
l'exécute en voyant passer son `TOOL_CALL_RESULT` sans erreur (`BROWSER_TOOLS` dans `agent.service.ts`).

## Bonus isolés (`libs/extras`)

- **Replay** (`py-replay`) : remplace seulement le modèle par des cassettes JSON. `REPLAY_REQUEST_LOG=fichier`
  enregistre chaque requête modèle : c'est ce qui permet le test sentinelle.
- **Inspecteur** (`web-inspector`) : tous les événements reçus par le navigateur, filtrables par canal.
  Branché seulement dans `app.config.ts` (`PROTOCOL_OBSERVER`) et `app.html` : `AgentService` ne le connaît pas.
