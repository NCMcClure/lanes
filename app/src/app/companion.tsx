/**
 * Finding the companion and keeping its status fresh.
 *
 * Phases: `connecting` until the shell (or the browser stand-in) says where the companion is;
 * `need-dev` in a browser with nothing to connect to; `down` when it doesn't answer; `ready` once
 * a status came back. Status and the source cards are re-read every few seconds, and at once
 * after anything changes.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ApiError, createApi, type Api, type Connection, type SourceCard, type Status } from '@/lib/api'
import {
  COMPANION_CHANGED,
  browserConnection,
  inTauri,
  narrowConnections,
  onShellEvent,
  restartCompanion,
  saveBrowserConnection,
  shellConnection,
} from '@/lib/shell'

const POLL_MS = 5000
/** The shell gives up on a companion that hasn't started within 30 s; the page waits a little longer. */
const CONNECT_LIMIT_MS = 40000

export type Phase =
  | { kind: 'connecting' }
  | { kind: 'need-dev' }
  | { kind: 'down'; message: string }
  | { kind: 'ready' }

interface CompanionValue {
  phase: Phase
  api: Api | null
  status: Status | null
  sources: SourceCard[] | null
  /** Re-read status and sources now. */
  refresh: () => Promise<void>
  /** Put one card the API just returned in place, without waiting for the next read. */
  replaceCard: (card: SourceCard) => void
  /** Try again after the companion stopped answering (restarts it inside the app). */
  retry: () => void
  /** Browser only: use this companion. */
  connectTo: (connection: Connection | null) => void
}

const CompanionContext = createContext<CompanionValue | null>(null)

export function useCompanion(): CompanionValue {
  const value = useContext(CompanionContext)
  if (!value) throw new Error('useCompanion needs a CompanionProvider')
  return value
}

export function CompanionProvider({ children }: { children: ReactNode }) {
  const [connection, setConnection] = useState<Connection | null>(null)
  const [phase, setPhase] = useState<Phase>({ kind: 'connecting' })
  const [status, setStatus] = useState<Status | null>(null)
  const [sources, setSources] = useState<SourceCard[] | null>(null)
  const api = useMemo(() => (connection ? createApi(connection) : null), [connection])
  const connectStarted = useRef(0) // set when the first look for the companion starts

  // Where is the companion?
  const locate = useCallback(async () => {
    if (!inTauri) {
      const found = browserConnection()
      if (found) setConnection(found)
      else setPhase({ kind: 'need-dev' })
      return
    }
    try {
      const shell = await shellConnection()
      if (shell.state === 'ready') {
        narrowConnections(shell.port)
        setConnection((old) => (old?.port === shell.port && old.token === shell.token ? old : { port: shell.port, token: shell.token }))
      } else if (shell.state === 'failed') {
        setPhase({ kind: 'down', message: shell.message })
      } else if (Date.now() - connectStarted.current > CONNECT_LIMIT_MS) {
        setPhase({ kind: 'down', message: 'The Lanes helper is taking too long to start.' })
      } else {
        setPhase((p) => (p.kind === 'ready' ? { kind: 'connecting' } : p))
      }
    } catch {
      setPhase({ kind: 'down', message: 'The Lanes app couldn’t start its helper.' })
    }
  }, [])

  useEffect(() => {
    connectStarted.current = Date.now()
    void locate()
    let stop = () => {}
    void onShellEvent(COMPANION_CHANGED, () => void locate()).then((unlisten) => (stop = unlisten))
    return () => stop()
  }, [locate])

  // While the shell is still starting the companion, ask again every second.
  useEffect(() => {
    if (!inTauri || phase.kind !== 'connecting' || connection) return
    const timer = window.setInterval(() => void locate(), 1000)
    return () => window.clearInterval(timer)
  }, [phase.kind, connection, locate])

  const refresh = useCallback(async () => {
    if (!api) return
    try {
      const [s, cards] = await Promise.all([api.status(), api.sources()])
      setStatus(s)
      setSources(cards)
      setPhase({ kind: 'ready' })
    } catch (e) {
      if (e instanceof ApiError && e.unreachable) {
        if (inTauri) {
          // The shell may have restarted it with a new token; ask where it is now.
          setPhase((p) => (p.kind === 'ready' ? { kind: 'connecting' } : p))
          connectStarted.current = Date.now()
          await locate()
        } else {
          setPhase({ kind: 'down', message: e.message })
        }
      } else {
        setPhase({ kind: 'down', message: e instanceof Error ? e.message : String(e) })
      }
    }
  }, [api, locate])

  useEffect(() => {
    if (!api) return
    void refresh()
    const timer = window.setInterval(() => void refresh(), POLL_MS)
    return () => window.clearInterval(timer)
  }, [api, refresh])

  const replaceCard = useCallback((card: SourceCard) => {
    setSources((old) => old?.map((c) => (c.id === card.id ? card : c)) ?? old)
  }, [])

  const retry = useCallback(() => {
    connectStarted.current = Date.now()
    setPhase({ kind: 'connecting' })
    if (inTauri) {
      setConnection(null)
      void restartCompanion().finally(() => void locate())
    } else {
      void refresh()
    }
  }, [locate, refresh])

  const connectTo = useCallback((next: Connection | null) => {
    saveBrowserConnection(next)
    setStatus(null)
    setSources(null)
    setConnection(next)
    setPhase(next ? { kind: 'connecting' } : { kind: 'need-dev' })
  }, [])

  const value = useMemo(
    () => ({ phase, api, status, sources, refresh, replaceCard, retry, connectTo }),
    [phase, api, status, sources, refresh, replaceCard, retry, connectTo],
  )
  return <CompanionContext.Provider value={value}>{children}</CompanionContext.Provider>
}
