# Generative UI de référence · PnL

Un agent répond à une question sur le PnL avec **une interface** (KPI, graphique Highcharts, grille AG Grid)
au lieu d'un texte. Projet volontairement petit pour comprendre, de bout en bout :

| Brique | Rôle | Où regarder |
|---|---|---|
| **AG-UI** | le tuyau agent ↔ navigateur (événements SSE) | `apps/orchestrator/src/orchestrator/main.py`, `apps/web/src/app/agent.service.ts` |
| **A2UI** | le contenu de l'interface (JSON déclaratif v0.9.1) | `apps/orchestrator/src/orchestrator/render.py` |
| **Catalogue** | la liste blanche des composants affichables | `libs/web-genui/src/catalog.ts`, `libs/catalog` |
| **A2A** | agent ↔ agent (Agent Card, message/send) | `apps/orchestrator/src/orchestrator/a2a_client.py`, `apps/data-agent` |
| **MCP** | agent ↔ outils de données | `apps/mcp-pnl/src/mcp_pnl/server.py` |
| **ViewSpec** | l'intention écrite par le LLM, transformée par du code en config AG Grid / Highcharts | `libs/catalog`, `libs/web-genui/src/build-*.ts` |

```mermaid
flowchart LR
  U([Utilisateur]) --> W["apps/web<br/>Angular 21 :4200"]
  W -- "AG-UI (POST + SSE)<br/>A2UI dans CUSTOM" --> O["apps/orchestrator<br/>agent UI (ADK) :8100"]
  O -- "A2A" --> D["apps/data-agent<br/>ADK :8101"]
  D -- "MCP" --> M["apps/mcp-pnl<br/>DuckDB :8102"]
  O -. LLM .-> L[(LLM on-prem<br/>API OpenAI)]
  D -. LLM .-> L
```

Détails : [docs/architecture.md](docs/architecture.md) · concepts : [docs/concepts.md](docs/concepts.md) ·
décisions : [docs/adr](docs/adr) · plan validé : [docs/plan-v4.html](docs/plan-v4.html).

## Démarrer

Prérequis : Node 24, [pnpm](https://pnpm.io) 9, [uv](https://docs.astral.sh/uv/), Google Chrome (tests E2E).

```bash
pnpm install
uv sync --all-packages
pnpm dev            # nx run-many -t serve --parallel=4 : web, orchestrator, data-agent, mcp-pnl
```

Ouvrir http://localhost:4200 et cliquer une suggestion. Le bouton **Inspecteur** montre chaque
événement AG-UI, chaque message A2UI et chaque action.

Par défaut tout tourne **sans serveur LLM** (`LLM_MODE=replay`) : seules les réponses du modèle sont
rejouées depuis `apps/*/cassettes/*.json`. Les protocoles, le calcul DuckDB et le navigateur tournent vraiment.

### Avec le modèle on-prem

```bash
cp .env.example .env   # puis LLM_MODE=live, LLM_BASE_URL, LLM_MODEL, LLM_API_KEY
pnpm dev
```

Le serveur doit accepter les appels d'outils (vLLM : `--enable-auto-tool-choice` et le parser d'outils du
modèle). `LLM_MODE=record` utilise le vrai modèle et enregistre ses réponses dans les cassettes.

### Données

- `DATASET=demo` (défaut) : un an de PnL généré (`data/generate_demo.py`, seed fixe). Le 27/11/2026, le book
  EQD-PAR-03 perd 2 M EUR, surtout en vega.
- `DATASET=fixture` : 3 books calculables à la main (`data/fixture/README.md`) : EQ-PAR-01 = **210 EUR**.

## Tester

```bash
pnpm test           # nx run-many -t test : pytest (Python), vitest (builders Angular), E2E backend
pnpm lint           # ruff + prettier
pnpm e2e            # Playwright : les 4 services sur la fixture, parcours complet dans Chrome
```

Le test E2E backend (`tests/test_backend_e2e.py`) vérifie notamment qu'une valeur **sentinelle** présente
dans les lignes de la fixture n'apparaît dans **aucune** requête envoyée aux LLM.

## Ports

| Service | Port | Variable |
|---|---|---|
| web | 4200 | — |
| orchestrator (AG-UI) | 8100 | `ORCHESTRATOR_PORT` |
| data-agent (A2A) | 8101 | `DATA_AGENT_PORT`, `DATA_AGENT_URL` |
| mcp-pnl (MCP) | 8102 | `MCP_PORT`, `MCP_URL` |

Les tests utilisent 8200-8202 (pytest) et 8300-8302 + 4300 (Playwright) pour tourner à côté de `pnpm dev`.

## Licences

AG Grid Enterprise (row grouping) et Highcharts sont des produits commerciaux. Sans clé, AG Grid affiche
un filigrane. La clé se passe au build via `define.AG_GRID_LICENSE_KEY` dans `apps/web/angular.json`
(ne jamais la committer).
