import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

// Unit tests of the app (layout.store.spec.ts). Same alias as tsconfig.json: vitest does not read TS path mappings.
export default defineConfig({
  root: fileURLToPath(new URL('./src', import.meta.url)),
  resolve: {
    alias: { '@genui/web-widgets': fileURLToPath(new URL('../../libs/web-widgets/src/index.ts', import.meta.url)) },
  },
});
