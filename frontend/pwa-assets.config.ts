// Icons for the web app manifest and iOS, generated from public/icon.svg by `pnpm icons`.
// The PNGs are committed, so builds don't need the image toolchain.
import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config'

const BRAND = '#0284c7'

export default defineConfig({
  headLinkOptions: { preset: '2023' },
  preset: {
    ...minimal2023Preset,
    // Padding filled with the brand colour, not white, so masks crop to a blue tile.
    maskable: {
      ...minimal2023Preset.maskable,
      sizes: [192, 512],
      resizeOptions: { background: BRAND, fit: 'contain' },
    },
    apple: { ...minimal2023Preset.apple, resizeOptions: { background: BRAND, fit: 'contain' } },
  },
  images: ['public/icon.svg'],
})
