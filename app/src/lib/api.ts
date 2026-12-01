/**
 * The companion's local API (companion/lanes_companion/api.py has the contract).
 *
 * Every request goes straight from the page to http://127.0.0.1:<port> with the bearer token the
 * shell handed over. Failures come back as ApiError: `message` is the companion's own plain
 * sentence, `field` names the setting it is about, and `unreachable` means nothing answered.
 */

export type SourceId = 'notes' | 'history' | 'media' | 'finance' | 'racing' | (string & {})

export interface Connection {
  port: number
  token: string
}

export interface SourceStatus {
  id: SourceId
  on: boolean
  /** The last attempt, whatever its result. */
  last_sync: number | null
  /** The last successful sync, or null if there has been none. */
  last_ok: number | null
  ok: boolean | null
  error: string | null
  counts: Record<string, unknown>
}

/** How the most recent call to the hub went. */
export type HubState = 'ok' | 'unreachable' | 'unknown_device' | 'not_paired' | 'unknown'

export interface Status {
  version: string
  paired: boolean
  hub: string | null
  device: string | null
  user: string | null
  hub_state: HubState
  /** When that call was made, or null. */
  hub_checked: number | null
  sources: SourceStatus[]
}

export type FieldType = 'text' | 'secret' | 'bool' | 'int' | 'list' | 'choice' | 'url' | 'folder' | 'note' | 'table'

export interface FieldSpec {
  key: string
  label: string
  type: FieldType
  required?: boolean
  default?: unknown
  choices?: string[]
  min?: number
  max?: number
  help?: string
  fields?: FieldSpec[]
}

export interface Extra {
  package: string
  for: string
  required: boolean
  installed: boolean
  /** True in the packaged app: a missing part is then not included in this version, rather than something to install. */
  bundled: boolean
}

export type Settings = Record<string, unknown>

export interface SourceCard {
  id: SourceId
  name: string
  reads: string
  leaves: string
  experimental: boolean
  /** null until this computer is paired. */
  offered: boolean | null
  on: boolean
  extras: Extra[]
  /** A short plain label for each counter key in the status counts. */
  count_labels: Record<string, string>
  fields: FieldSpec[]
  /** Current values; a secret is MASK when set and "" when not. */
  settings: Settings
}

export interface PairResult {
  paired: true
  hub: string
  device: string
  user: string
  offered: string[]
}

export interface SyncResult {
  ok: boolean
  sources: SourceStatus[]
}

export interface NotesPreview {
  source: 'notes'
  count: number
  excluded: number
  sample: string[]
}

export interface HistoryPreview {
  source: 'history'
  count: number
  dropped: number
  browsers: string[]
  sample: { at: number; url: string; title: string }[]
}

export type Preview = NotesPreview | HistoryPreview

export interface LogPage {
  lines: { n: number; text: string }[]
  last: number
}

/** How a saved secret comes back, and how to send it back unchanged. */
export const MASK = '********'

export class ApiError extends Error {
  readonly status: number
  readonly field?: string
  readonly unreachable: boolean

  constructor(message: string, status: number, field?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.field = field
    // 401: the token is stale, which happens when the shell restarted the companion.
    this.unreachable = status === 0 || status === 401
  }
}

const UNREACHABLE = "The Lanes helper on this computer isn't answering."

export interface Api {
  status(): Promise<Status>
  pair(link: string): Promise<PairResult>
  unpair(): Promise<{ paired: false }>
  sources(): Promise<SourceCard[]>
  updateSource(id: SourceId, change: { on?: boolean; settings?: Settings }): Promise<SourceCard>
  sync(source?: SourceId | null): Promise<SyncResult>
  preview(source: 'notes' | 'history'): Promise<Preview>
  log(after: number): Promise<LogPage>
}

export function createApi(connection: Connection): Api {
  const base = `http://127.0.0.1:${connection.port}`

  async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    let response: Response
    try {
      response = await fetch(base + path, {
        method,
        headers: {
          Authorization: `Bearer ${connection.token}`,
          ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        cache: 'no-store',
      })
    } catch {
      throw new ApiError(UNREACHABLE, 0)
    }
    let data: unknown = null
    try {
      data = await response.json()
    } catch {
      // An empty or non-JSON answer: handled below by status.
    }
    if (!response.ok) {
      const reply = (data ?? {}) as { error?: unknown; field?: unknown }
      const message = typeof reply.error === 'string' ? reply.error : `The Lanes helper answered with an error (${response.status}).`
      throw new ApiError(message, response.status, typeof reply.field === 'string' ? reply.field : undefined)
    }
    return data as T
  }

  return {
    status: () => request<Status>('GET', '/v1/status'),
    pair: (link) => request<PairResult>('POST', '/v1/pair', { link }),
    unpair: () => request<{ paired: false }>('POST', '/v1/unpair', {}),
    sources: async () => (await request<{ sources: SourceCard[] }>('GET', '/v1/sources')).sources,
    updateSource: (id, change) => request<SourceCard>('PUT', `/v1/sources/${encodeURIComponent(id)}`, change),
    sync: (source = null) => request<SyncResult>('POST', '/v1/sync', { source }),
    preview: (source) => request<Preview>('GET', `/v1/preview/${source}`),
    log: (after) => request<LogPage>('GET', `/v1/log?after=${after}`),
  }
}
