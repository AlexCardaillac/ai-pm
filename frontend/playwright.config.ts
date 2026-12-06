// End-to-end tests on a phone-sized screen, against the production build (`vite preview`,
// so the real service worker runs) and a throwaway API (scripts/e2e_server.py).
// Run with `just e2e`. Postgres must be up (`just db-up`).
import { defineConfig, devices } from '@playwright/test'

const WEB_PORT = 4174
const API_PORT = 8001
const isCI = Boolean(process.env.CI)

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false, // one shared database and one session
  workers: 1,
  retries: isCI ? 1 : 0,
  reporter: isCI ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    ...devices['Pixel 7'],
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'setup', testMatch: /auth\.setup\.ts/ },
    {
      name: 'phone',
      dependencies: ['setup'],
      use: { storageState: 'e2e/.auth/state.json' },
      testIgnore: /auth\.setup\.ts/,
    },
  ],
  webServer: [
    {
      command: 'uv run --directory ../backend python ../scripts/e2e_server.py',
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      env: { E2E_API_PORT: String(API_PORT), E2E_WEB_ORIGIN: `http://localhost:${WEB_PORT}` },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      // Its own build folder, and past Vite's one-preview lock, so `just e2e` can run while
      // `just phone` serves dist/ to the phone on port 4173.
      command: `pnpm exec tsc -b && pnpm exec vite build --outDir dist-e2e && pnpm exec vite preview --outDir dist-e2e --port ${WEB_PORT} --strictPort --bypass-lock`,
      url: `http://localhost:${WEB_PORT}`,
      env: { VITE_API_PROXY: `http://127.0.0.1:${API_PORT}` },
      reuseExistingServer: false,
      timeout: 180_000,
    },
  ],
})
