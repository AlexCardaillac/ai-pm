/// <reference types="vitest/config" />
import { readFileSync } from 'node:fs'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { type ProxyOptions, defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

const packageVersion = (
  JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf-8')) as { version: string }
).version
// Release images are built with APP_VERSION set to the git tag (v1.2.3). Without it the build
// uses package.json's version, the same dev version as the API (backend/app/__init__.py).
const release = process.env.APP_VERSION?.trim().replace(/^v/, '') ?? ''
const version = release || packageVersion

// In docker-compose.dev.yml the API is reachable as http://api:8000.
const apiTarget = process.env.VITE_API_PROXY ?? 'http://127.0.0.1:8000'
// Keep the browser's Origin header: the API checks it against APP_ORIGINS (CSRF defence).
const proxy: Record<string, ProxyOptions> = { '/api': { target: apiTarget } }
// `just phone` serves the build through Tailscale Serve at https://<pc>.<tailnet>.ts.net.
const allowedHosts = ['.ts.net']

// The light canvas colour (src/index.css), so the status bar blends into the app.
const CANVAS = '#fdf6f5'

// https://vite.dev/config/
export default defineConfig({
  define: { __APP_VERSION__: JSON.stringify(version), __APP_RELEASE__: JSON.stringify(release !== '') },
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      strategies: 'injectManifest',
      srcDir: 'src',
      filename: 'sw.ts',
      registerType: 'prompt',
      injectRegister: false, // src/shell/UpdateToast.tsx registers it
      injectManifest: { globPatterns: ['**/*.{js,css,html,svg,png,ico,woff2}'] },
      manifest: {
        id: '/',
        name: 'AI PM',
        short_name: 'AI PM',
        description: 'Tasks, plans and reminders from your phone',
        start_url: '/today',
        scope: '/',
        display: 'standalone',
        orientation: 'portrait',
        background_color: CANVAS,
        theme_color: CANVAS,
        // Generated from public/icon.svg by `pnpm icons` (pwa-assets.config.ts).
        icons: [
          { src: '/pwa-64x64.png', sizes: '64x64', type: 'image/png' },
          { src: '/pwa-192x192.png', sizes: '192x192', type: 'image/png' },
          { src: '/pwa-512x512.png', sizes: '512x512', type: 'image/png' },
          { src: '/maskable-icon-192x192.png', sizes: '192x192', type: 'image/png', purpose: 'maskable' },
          { src: '/maskable-icon-512x512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
        // Android shows these on a long press of the icon; iOS ignores them.
        shortcuts: [
          {
            name: 'Add task',
            short_name: 'Add',
            url: '/today?add=1',
            icons: [{ src: '/pwa-192x192.png', sizes: '192x192', type: 'image/png' }],
          },
          {
            name: 'Chat',
            short_name: 'Chat',
            url: '/chat/new',
            icons: [{ src: '/pwa-192x192.png', sizes: '192x192', type: 'image/png' }],
          },
        ],
      },
      devOptions: { enabled: false },
    }),
  ],
  server: {
    // Bind mounts from Windows/macOS into Docker don't deliver file events; poll instead.
    watch: process.env.VITE_USE_POLLING === 'true' ? { usePolling: true, interval: 300 } : {},
    proxy,
    allowedHosts,
  },
  preview: { proxy, allowedHosts },
  test: {
    environment: 'node',
    include: ['src/**/*.test.{ts,tsx}'],
  },
})
