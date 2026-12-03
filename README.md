# Piloter une application depuis le chat · PnL

Un agent **pilote une application de reporting PnL existante** : il bascule un widget en graphique, en ajoute un
depuis la bibliothèque, en crée un comme le wizard, règle tooltips et axes, explique une perte, enregistre le layout.
Il ne dessine aucun écran : il modifie l'état de l'application, comme un utilisateur, et un clic annule son action.
Projet volontairement petit pour comprendre, de bout en bout :

| Brique | Rôle | Où regarder |
|---|---|---|
| **AG-UI** | navigateur ↔ agent : message + état de la page à l'aller, `STATE_DELTA` au retour | `apps/web/src/app/agent.service.ts`, `apps/orchestrator/src/orchestrator/main.py` |
| **LayoutStore** | le seul point d'entrée des modifications de la page (clic, wizard, agent) | `apps/web/src/app/layout.store.ts` |
| **Contrats** | ce que l'agent voit (`AgentState`) et peut écrire (`WizardModel`, `Presentation`) | `libs/contracts`, `libs/web-widgets/src/contracts.ts` |
| **Wizard** | intention ⇄ config sauvegardée, la même pour l'utilisateur et l'agent | `libs/web-widgets/src/wizard.ts` |
| **A2A** | agent ↔ agent : totaux et explications | `apps/orchestrator/src/orchestrator/a2a_client.py`, `apps/data-agent` |
| **MCP** | la porte des agents vers le backend de l'app | `apps/mcp-pnl/src/mcp_pnl/server.py` → `apps/app-api` |

```mermaid
flowchart LR
  U([Utilisateur]) --> W["apps/web<br/>Angular 21 :4200"]
  W -- "REST /api" --> API["apps/app-api<br/>backend de l'app :8103"]
  W -- "AG-UI (POST + SSE)<br/>state · STATE_DELTA" --> O["apps/orchestrator<br/>agent (ADK) :8100"]
  O -- "A2A" --> D["apps/data-agent<br/>ADK :8101"]
  D -- "MCP" --> M["apps/mcp-pnl<br/>façade :8102"]
  M -- "HTTP" --> API
  O -. LLM .-> L[(LLM<br/>API OpenAI)]
  D -. LLM .-> L
```

Lire le code dans l'ordre d'une requête : [docs/learn.md](docs/learn.md) · architecture :
[docs/architecture.md](docs/architecture.md) · décisions : [docs/adr](docs/adr) · plan : [docs/plan-v5.html](docs/plan-v5.html).

## Démarrer

Prérequis : Node 24 (avec son npm 10+), [uv](https://docs.astral.sh/uv/), Google Chrome (tests E2E).

```bash
npm install
uv sync --all-packages
npm run dev        # nx run-many -t serve --parallel=5 : web, app-api, orchestrator, data-agent, mcp-pnl
```

Ouvrir http://localhost:4200 : la Vue « PnL par desk », le « Cockpit Equity » et un cockpit de 200 widgets.
L'application marche seule (wizard, bibliothèque, drill, versions de layout) ; le chat à droite la pilote, et ses
suggestions rejouent les scénarios de démo. Le bouton **Inspecteur** montre chaque événement AG-UI, chaque
`STATE_DELTA` (appliqué ou refusé) et chaque action exécutée par le navigateur.

Par défaut tout tourne **sans serveur LLM** (`LLM_MODE=replay`) : seules les réponses du modèle sont
rejouées depuis `apps/*/cassettes/*.json`. Les protocoles, le calcul DuckDB et le navigateur tournent vraiment.

### Avec le modèle on-prem

```bash
cp .env.example .env   # puis LLM_MODE=live, LLM_BASE_URL, LLM_MODEL, LLM_API_KEY
npm run dev
```

Le serveur doit accepter les appels d'outils (vLLM : `--enable-auto-tool-choice` et le parser d'outils du
modèle). `LLM_MODE=record` utilise le vrai modèle et enregistre ses réponses dans les cassettes.

### Données

- `DATASET=demo` (défaut) : un an de PnL généré (`data/generate_demo.py`, seed fixe). Le 27/11/2026, le book
  EQD-PAR-03 perd 2 M EUR, surtout en vega.
- `DATASET=fixture` : 3 books calculables à la main (`data/fixture/README.md`) : EQ-PAR-01 = **210 EUR**.

## Tester

```bash
npm test           # nx run-many -t test : pytest, vitest (contrats, builders, LayoutStore), E2E backend
npm run lint       # ruff + prettier
npm run e2e        # Playwright : les 5 services sur la fixture, l'app seule puis les scénarios du chat
```

Le test E2E backend (`tests/test_backend_e2e.py`) vérifie notamment qu'un trader **sentinelle**, présent dans les
lignes de la fixture et sélectionné dans la grille, n'apparaît dans aucune requête aux LLM, aucun résultat d'outil,
aucun `STATE_DELTA` ni aucun log d'agent.

## Ports

| Service | Port | Variable |
|---|---|---|
| web | 4200 | — |
| orchestrator (AG-UI) | 8100 | `ORCHESTRATOR_PORT` |
| data-agent (A2A) | 8101 | `DATA_AGENT_PORT`, `DATA_AGENT_URL` |
| mcp-pnl (MCP) | 8102 | `MCP_PORT`, `MCP_URL` |
| app-api (REST) | 8103 | `APP_API_PORT`, `APP_API_URL` |

Les tests utilisent 8200-8203 (pytest) et 8300-8303 + 4300 (Playwright) pour tourner à côté de `npm run dev`.

## Licences

AG Grid Enterprise (row grouping) et Highcharts sont des produits commerciaux. Sans clé, AG Grid affiche
un filigrane. La clé se passe au build via `define.AG_GRID_LICENSE_KEY` dans `apps/web/angular.json`
(ne jamais la committer).
