/** Words and states for the source cards: what a person reads, derived from the API's fields. */
import type { HubState, SourceCard, SourceStatus } from '@/lib/api'

export type SourceState = 'off' | 'on' | 'waiting' | 'needs' | 'not-offered'

export interface StateSummary {
  state: SourceState
  /** One short phrase: "on", "off", "needs something", "not offered by your hub". */
  label: string
  /** A sentence to show beside it, when there is one. */
  detail: string | null
}

export function summarize(
  card: SourceCard,
  status: SourceStatus | undefined,
  paired: boolean,
  hubState?: HubState,
): StateSummary {
  if (card.offered === false) {
    return {
      state: 'not-offered',
      label: 'not offered by your hub',
      detail: 'Your hub doesn’t offer this yet. Ask whoever runs your hub to switch it on.',
    }
  }
  if (!card.on) return { state: 'off', label: 'off', detail: null }
  const missing = card.extras.find((x) => x.required && !x.installed)
  if (missing) {
    return { state: 'needs', label: 'needs something', detail: extraSentence(missing.for, true, missing.bundled) }
  }
  if (status?.ok === false) {
    // A hub-wide problem is said once at the top of the screen; the source itself is fine.
    const hub = hubProblem(hubState)
    if (hub === 'unreachable') {
      return { state: 'waiting', label: 'on, waiting for your hub', detail: 'It syncs as soon as your hub can be reached.' }
    }
    if (hub === 'unknown-device') {
      return { state: 'needs', label: 'needs pairing again', detail: 'Your hub no longer knows this computer.' }
    }
    return { state: 'needs', label: 'needs something', detail: sentence(status.error ?? 'The last sync didn’t work.') }
  }
  if (!paired) return { state: 'waiting', label: 'on, waiting for pairing', detail: null }
  if (!status?.last_sync) return { state: 'waiting', label: 'on, first sync soon', detail: null }
  return { state: 'on', label: 'on', detail: null }
}

/**
 * "synced 4 minutes ago", or "last tried 4 minutes ago" when that attempt failed: the API's
 * last_sync is the time of the last attempt, whatever its result; last_ok the last that worked.
 */
export function lastSyncPhrase(status: SourceStatus | undefined): string | null {
  if (!status?.last_sync) return null
  if (status.ok !== false) return `synced ${ago(status.last_ok ?? status.last_sync)}`
  return status.last_ok ? `last synced ${ago(status.last_ok)}` : `last tried ${ago(status.last_sync)}`
}

/** One sentence about an optional part this copy of the companion doesn't have. */
export function extraSentence(purpose: string, required: boolean, bundled = false): string {
  if (bundled) return `${capitalize(purpose)}: this part is not included in this version of the app.`
  return required
    ? `This needs an extra part for ${purpose}, and this copy of Lanes doesn’t include it, so it can’t run yet.`
    : `${capitalize(purpose)} needs an extra part this copy of Lanes doesn’t include; everything else works without it.`
}

/** A hub-wide problem, worth saying once at the top rather than on every card; from the API's hub_state. */
export function hubProblem(hubState: HubState | undefined): 'unreachable' | 'unknown-device' | null {
  if (hubState === 'unreachable') return 'unreachable'
  if (hubState === 'unknown_device') return 'unknown-device'
  return null
}

export function capitalize(text: string): string {
  return text ? text[0].toUpperCase() + text.slice(1) : text
}

/** Sync errors arrive as fragments ("could not reach the hub (...)"); give them a capital and a full stop. */
export function sentence(text: string): string {
  const t = capitalize(text.trim())
  return /[.!?]$/.test(t) ? t : `${t}.`
}

/** The numbers from a sync, in words: [["notes found", 12], ["sent", 0]]. The labels come from the source's card. */
export function countsInWords(counts: Record<string, unknown>, labels: Record<string, string> = {}): [string, number][] {
  return Object.entries(counts)
    .filter((entry): entry is [string, number] => typeof entry[1] === 'number' && entry[0] !== 'present')
    .map(([key, value]) => [labels[key] ?? key, value])
}

const relative = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })

/** "just now", "4 minutes ago", "yesterday", or a date. */
export function ago(epochSeconds: number | null | undefined, now = Date.now()): string {
  if (!epochSeconds) return 'never'
  const seconds = Math.round(now / 1000 - epochSeconds)
  if (seconds < 45) return 'just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return relative.format(-minutes, 'minute')
  const hours = Math.round(minutes / 60)
  if (hours < 24) return relative.format(-hours, 'hour')
  const days = Math.round(hours / 24)
  if (days < 7) return relative.format(-days, 'day')
  return new Date(epochSeconds * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

export function clockTime(epochSeconds: number): string {
  return new Date(epochSeconds * 1000).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

/** "https://hub.example.org" -> "hub.example.org". */
export function hostOf(url: string | null): string {
  if (!url) return ''
  try {
    return new URL(url).host
  } catch {
    return url
  }
}
