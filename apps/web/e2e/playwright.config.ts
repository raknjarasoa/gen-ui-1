import { join } from 'node:path';
import { defineConfig } from '@playwright/test';

/** Full stack on the hand-checkable fixture, LLM in replay mode, on ports that do not clash with `npm run dev`.
 * Re-record the cassettes with `LLM_MODE=record` (and LLM_* set): one pass, mind the budget rule in AGENTS.md. */
const llmMode = process.env['LLM_MODE'] ?? 'replay';
const env = {
  LLM_MODE: llmMode,
  DATASET: 'fixture',
  ORCHESTRATOR_PORT: '8300',
  DATA_AGENT_PORT: '8301',
  MCP_PORT: '8302',
  APP_API_PORT: '8303',
  APP_API_URL: 'http://127.0.0.1:8303',
  MCP_URL: 'http://127.0.0.1:8302/mcp',
  DATA_AGENT_URL: 'http://127.0.0.1:8301',
};
const root = join(__dirname, '../../..');
const web = join(__dirname, '..');

export default defineConfig({
  testDir: '.',
  timeout: llmMode === 'replay' ? 60_000 : 240_000,
  expect: { timeout: llmMode === 'replay' ? 5_000 : 45_000 }, // a real model takes seconds per answer
  workers: 1, // one shared app-api: a version saved by one test is the page another test opens
  use: { baseURL: 'http://localhost:4300', channel: 'chrome', trace: 'retain-on-failure' },
  webServer: [
    { command: 'uv run python -m app_api.main', cwd: root, port: 8303, env },
    { command: 'uv run python -m mcp_pnl.server', cwd: root, port: 8302, env },
    { command: 'sleep 2 && uv run python -m data_agent.main', cwd: root, port: 8301, env },
    { command: 'uv run python -m orchestrator.main', cwd: root, url: 'http://127.0.0.1:8300/health', env },
    {
      command: `${root}/node_modules/.bin/ng serve --port 4300 --proxy-config e2e/proxy.e2e.json`,
      cwd: web,
      url: 'http://localhost:4300',
    },
  ],
});
