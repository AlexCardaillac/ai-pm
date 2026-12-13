// Smoke test of the production stack (`just prod-up`, then `just prod-smoke`): the real
// images behind Caddy on http://localhost:8080, with Caddy's headers and CSP. The password
// is the throwaway one `just prod-up` wrote to ../.env.smoke.
import { readFileSync } from 'node:fs'

import { defineConfig, devices } from '@playwright/test'

function smokeEnv(): Record<string, string> {
  const text = readFileSync(new URL('../.env.smoke', import.meta.url), 'utf-8')
  const entries = text
    .split('\n')
    .map((line) => /^([A-Z_]+)='(.*)'$/.exec(line.trim()))
    .filter((match) => match !== null)
    .map((match) => [match[1], match[2]] as const)
  return Object.fromEntries(entries)
}

const env = smokeEnv()
process.env.SMOKE_PASSWORD = env.SMOKE_PASSWORD

export default defineConfig({
  testDir: './e2e-smoke',
  workers: 1,
  reporter: 'list',
  use: {
    ...devices['Pixel 7'],
    baseURL: `http://localhost:${env.AIPM_HTTP_PORT ?? '8080'}`,
    trace: 'retain-on-failure',
  },
})
