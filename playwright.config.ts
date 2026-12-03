import { defineConfig } from '@playwright/test'

const baseURL = 'http://127.0.0.1:8787'

export default defineConfig({
  testDir: './tests/e2e',
  workers: 1,
  timeout: 30000,
  use: { baseURL, screenshot: 'only-on-failure', trace: 'retain-on-failure' },
  webServer: {
    command: 'uv run python scripts/browser-server.py',
    url: baseURL + '/api/health',
    timeout: 30000,
  },
})
