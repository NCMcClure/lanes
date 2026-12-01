/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Development only: the port of a companion started with `serve-ui`. */
  readonly VITE_COMPANION_PORT?: string
  /** Development only: the token that companion printed. */
  readonly VITE_COMPANION_TOKEN?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

/** The app's version, from package.json (vite.config.ts). */
declare const __APP_VERSION__: string
