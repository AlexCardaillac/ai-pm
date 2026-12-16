/// <reference types="vite-plugin-pwa/react" />

/** The release tag without its "v", or package.json's version outside a release (vite.config.ts). */
declare const __APP_VERSION__: string
/** Whether this build came from a release (APP_VERSION was set). */
declare const __APP_RELEASE__: boolean
