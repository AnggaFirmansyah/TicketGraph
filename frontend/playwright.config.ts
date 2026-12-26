import { defineConfig } from '@playwright/test'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

// Offline agent, throwaway database, own ports. Uses the installed Chrome locally and Chromium in CI.
process.env.E2E_DB ??= join(mkdtempSync(join(tmpdir(), 'ticketgraph-')), 'e2e.db')
const python = 'uv run --no-sync python'
const env = {
  TICKETGRAPH_DB: process.env.E2E_DB,
  ADMIN_PASSWORD: 'e2e-test-password',
  ADMIN_EMAIL: 'admin@ticketgraph.local',
  LLM_PROVIDER: process.env.E2E_LLM ?? 'none',
  STORE_API_URL: 'http://127.0.0.1:8181',
  STORE_API_TOKEN: 'mock-store-token',
  STORE_PORT: '8181',
}

export default defineConfig({
  testDir: 'e2e',
  outputDir: 'test-results',
  forbidOnly: !!process.env.CI,
  fullyParallel: true,
  workers: 4,
  use: {
    baseURL: 'http://127.0.0.1:8180',
    channel: process.env.CI ? undefined : 'chrome',
    locale: 'id-ID',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'desktop', testIgnore: /screenshots/, use: { viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', testIgnore: /screenshots/, use: { viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true } },
    { name: 'screenshots', testMatch: /screenshots/, use: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.5 } },
  ],
  webServer: [
    { command: `${python} -m backend.mock_store`, cwd: '..', env, url: 'http://127.0.0.1:8181/docs' },
    { command: `${python} -m uvicorn backend.api:app --port 8180`, cwd: '..', env, url: 'http://127.0.0.1:8180/api/health' },
  ],
})
