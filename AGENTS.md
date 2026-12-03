# Repository Guidelines

Reference project: an agent drives an existing Angular 21 app from a chat (shared state, no generated screens).
Python agents (Google ADK), AG-UI, A2A, MCP. Start with `README.md`, then `docs/learn.md`, `docs/architecture.md`, `docs/adr/`.

## Layout

- `apps/web` Angular CLI app (own `angular.json`, no `package.json`: JS deps live at the root). Libs are
  consumed through TS path aliases `@genui/web-widgets`, `@genui/web-inspector` (see `apps/web/tsconfig.json`).
- `apps/{app-api,orchestrator,data-agent,mcp-pnl}` and `libs/{py-common,contracts,extras/py-replay}`: uv workspace members
  (src layout). Each Python app = `agent.py` (logic) + `main.py` (server).
- `libs/extras/*` are optional extras (replay LLM, protocol inspector): the main path must not import them,
  except `py_common.llm` which imports `py_replay` lazily in replay mode.
- Nx only orchestrates commands (`project.json` per project, `nx:run-commands`); there is no Nx plugin.

## Commands

- `npm install && uv sync --all-packages` then `npm run dev` (5 services, ports 4200/8100-8103).
- `npm test`, `npm run lint`, `npm run e2e` (Playwright uses the installed Google Chrome).
- The global `/usr/local/bin/npm` on the maintainer machine is an old v7 that shadows Node 24's own npm: prefix PATH with `~/.local/share/mise/installs/node/24.22.0/bin` (or call `mise exec -- npm`).
- After changing a contract in `libs/contracts` (Python), run `uv run python libs/contracts/export_schema.py` and
  update the TS mirror `libs/web-widgets/src/contracts.ts`; tests check both against `libs/contracts/*.example.json`.
- After changing `data/generate_demo.py`, rerun it and the replay cassettes still have to match.
- Playwright runs with one worker: the tests share one in-memory app-api (saved layout versions).

## Live LLM tests: absolute budget rule

`LLM_MODE=live` or `record` spends real money on the maintainer's own API key. Never exceed **0.05 USD per
session** without asking first.

- Iterate in replay (free). Go live only for a final check: one short pass per change, on a fresh thread, using
  the cheapest model (`deepseek-flash`). No loops, no repeated full runs.
- Read the balance before and after, and report the difference. The balance call costs no tokens:
  `curl -s https://api.deepseek.com/user/balance -H "Authorization: Bearer $DEEPSEEK_API_KEY"`.

## Rules worth knowing

- PnL rows only go app-api -> widget (`POST /api/compute`); agents get totals through MCP. The selection's
  book/trader names stay out of prompts, tool results, STATE_DELTA and agent logs:
  `tests/test_backend_e2e.py::test_no_row_ever_reaches_an_llm` guards it with a sentinel trader.
- Every page change goes through `apps/web/src/app/layout.store.ts`; the agent's changes arrive as one
  STATE_DELTA per widget starting with `test rev` (`apps/orchestrator/src/orchestrator/agent_state.py`).
- Code is meant to be read to learn (plan v5, section 0): one file per concept, 200 lines max, same names in
  Python and TypeScript; keep `docs/learn.md` (reading order) in sync.
- The data agent computes without an LLM for DataPart queries; only text questions go to `pnl_explainer`.
- Log events are named `<protocol>.<action>` and carry `trace_id` (= AG-UI runId).

## Commits and Pull Requests

Short imperative subjects. Describe what changed and how it was verified; screenshots for UI changes.
