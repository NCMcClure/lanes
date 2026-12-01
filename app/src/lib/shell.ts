/**
 * What the desktop shell (src-tauri) offers the page, and what stands in for it in a browser.
 *
 * Inside Tauri, the companion's port and token come from the `companion_connection` command.
 * In a browser (`npm run dev`), they come from VITE_COMPANION_PORT / VITE_COMPANION_TOKEN or from
 * the connect panel, which keeps them for this tab only. The Tauri packages are imported lazily,
 * so the browser build never touches them.
 */
import type { Connection } from '@/lib/api'

export const inTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window

/** The shell's events (src-tauri/src/lib.rs and companion.rs). */
export const COMPANION_CHANGED = 'companion-changed'
export const TRAY_SYNC = 'tray-sync'

export type ShellConnection =
  | { state: 'starting' }
  | { state: 'ready'; port: number; token: string }
  | { state: 'failed'; message: string }

export async function shellConnection(): Promise<ShellConnection> {
  const { invoke } = await import('@tauri-apps/api/core')
  return invoke<ShellConnection>('companion_connection')
}

export async function restartCompanion(): Promise<void> {
  const { invoke } = await import('@tauri-apps/api/core')
  await invoke('restart_companion')
}

/** Listen to a shell event; resolves to the function that stops listening. Outside Tauri it does nothing. */
export async function onShellEvent<T>(name: string, callback: (payload: T) => void): Promise<() => void> {
  if (!inTauri) return () => {}
  const { listen } = await import('@tauri-apps/api/event')
  return listen<T>(name, (event) => callback(event.payload))
}

/** The system's folder picker; null when cancelled. Only inside Tauri. */
export async function pickFolder(title: string): Promise<string | null> {
  const { open } = await import('@tauri-apps/plugin-dialog')
  const chosen = await open({ directory: true, multiple: false, title })
  return typeof chosen === 'string' ? chosen : null
}

export const startAtLogin = {
  async get(): Promise<boolean> {
    const { isEnabled } = await import('@tauri-apps/plugin-autostart')
    return isEnabled()
  },
  async set(on: boolean): Promise<void> {
    const { enable, disable } = await import('@tauri-apps/plugin-autostart')
    await (on ? enable() : disable())
  },
}

/**
 * The shell's CSP allows connections to any port on 127.0.0.1, since it is written before the
 * companion picks one. Once the port is known, a second policy narrows that to the one port: a
 * page is held to every policy it has, so this can only take permissions away. The shell asks
 * for the same port when it restarts the companion; if it ever gets another, the page reloads
 * so the narrowing starts fresh.
 */
let narrowedTo: number | null = null

export function narrowConnections(port: number): void {
  if (!inTauri || !import.meta.env.PROD) return
  if (narrowedTo === port) return
  if (narrowedTo !== null) {
    window.location.reload()
    return
  }
  const meta = document.createElement('meta')
  meta.httpEquiv = 'Content-Security-Policy'
  meta.content = `connect-src ipc: http://ipc.localhost http://127.0.0.1:${port}`
  document.head.appendChild(meta)
  narrowedTo = port
}

/* --- the browser stand-in ---------------------------------------------------- */

const DEV_KEY = 'lanes.dev-connection'

export function browserConnection(): Connection | null {
  const port = Number(import.meta.env.VITE_COMPANION_PORT)
  const token = import.meta.env.VITE_COMPANION_TOKEN
  if (port && token) return { port, token }
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(DEV_KEY) ?? 'null') as Connection | null
    if (saved && typeof saved.port === 'number' && typeof saved.token === 'string') return saved
  } catch {
    // Storage blocked or unreadable: ask again.
  }
  return null
}

export function saveBrowserConnection(connection: Connection | null): void {
  try {
    if (connection) window.sessionStorage.setItem(DEV_KEY, JSON.stringify(connection))
    else window.sessionStorage.removeItem(DEV_KEY)
  } catch {
    // Storage blocked: it lasts for this page view only.
  }
}

/** Reads `{"port": n, "token": "..."}` (the companion's first line), or "port token". */
export function parseConnectionLine(text: string): Connection | null {
  const trimmed = text.trim()
  try {
    const data = JSON.parse(trimmed) as { port?: unknown; token?: unknown }
    if (typeof data.port === 'number' && typeof data.token === 'string' && data.token) {
      return { port: data.port, token: data.token }
    }
  } catch {
    const [port, token] = trimmed.split(/\s+/)
    if (Number(port) > 0 && token) return { port: Number(port), token }
  }
  return null
}
