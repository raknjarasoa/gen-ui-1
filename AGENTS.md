# Repository Guidelines

Reference project for Generative UI: Angular 21 front, Python agents (Google ADK), AG-UI, A2UI v0.9, A2A, MCP.
Start with `README.md`, then `docs/architecture.md` and `docs/adr/`.

## Layout

- `apps/web` Angular CLI app (own `angular.json`, no `package.json`: JS deps live at the root). Libs are
  consumed through TS path aliases `@genui/web-widgets`, `@genui/web-inspector` (see `apps/web/tsconfig.json`).
- `apps/{orchestrator,data-agent,mcp-pnl}` and `libs/{py-common,contracts,extras/py-replay}`: uv workspace members
  (src layout). Each Python app = `agent.py` (logic) + `main.py` (server).
- `libs/extras/*` are optional extras (replay LLM, protocol inspector): the main path must not import them,
  except `py_common.llm` which imports `py_replay` lazily in replay mode.
- Nx only orchestrates commands (`project.json` per project, `nx:run-commands`); there is no Nx plugin.

## Commands

- `npm install && uv sync --all-packages` then `npm run dev` (4 services, ports 4200/8100/8101/8102).
- `npm test`, `npm run lint`, `npm run e2e` (Playwright uses the installed Google Chrome).
- The global `/usr/local/bin/npm` on the maintainer machine is an old v7 that shadows Node 24's own npm: prefix PATH with `~/.local/share/mise/installs/node/24.22.0/bin` (or call `mise exec -- npm`).
- After changing a contract in `libs/contracts` (Python), run `uv run python libs/contracts/export_schema.py` and
  update the TS mirror `libs/web-widgets/src/contracts.ts`; tests check both against `libs/contracts/*.example.json`.
- After changing `data/generate_demo.py`, rerun it and the replay cassettes still have to match.

## Live LLM tests: absolute budget rule

`LLM_MODE=live` or `record` spends real money on the maintainer's own API key. Never exceed **0.05 USD per
session** without asking first.

- Iterate in replay (free). Go live only for a final check: one short pass per change, on a fresh thread, using
  the cheapest model (`deepseek-flash`). No loops, no repeated full runs.
- Read the balance before and after, and report the difference. The balance call costs no tokens:
  `curl -s https://api.deepseek.com/user/balance -H "Authorization: Bearer $DEEPSEEK_API_KEY"`.

## Rules worth knowing

- PnL rows must never reach an LLM: tools return totals only, A2UI goes through the AG-UI `CUSTOM` event.
  `tests/test_backend_e2e.py::test_no_row_ever_reaches_an_llm` guards it with a sentinel trader.
- The data agent computes without an LLM for DataPart queries; only text questions go to `pnl_explainer`.
- Log events are named `<protocol>.<action>` and carry `trace_id` (= AG-UI runId).

## Commits and Pull Requests

Short imperative subjects. Describe what changed and how it was verified; screenshots for UI changes.
