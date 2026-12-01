import { readFileSync } from 'node:fs'
import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'
import { THEME_INIT_SCRIPT } from './src/lib/theme.ts'

/** The design system wants its theme script first in <head>, so the first paint is already in the right theme. */
const themeFirst: Plugin = {
  name: 'theme-first',
  transformIndexHtml: () => [{ tag: 'script', children: THEME_INIT_SCRIPT, injectTo: 'head-prepend' }],
}

const pkg = JSON.parse(readFileSync(path.resolve(import.meta.dirname, 'package.json'), 'utf8')) as { version: string }

// The dev server's port is fixed because the desktop shell is told to load it, and the companion
// accepts this origin (http://localhost:1420) when started with LANES_COMPANION_DEV=1.
export default defineConfig({
  plugins: [react(), tailwindcss(), themeFirst],
  resolve: { alias: { '@': path.resolve(import.meta.dirname, './src') } },
  define: { __APP_VERSION__: JSON.stringify(pkg.version) },
  clearScreen: false,
  server: { port: 1420, strictPort: true, watch: { ignored: ['**/src-tauri/**'] } },
})
