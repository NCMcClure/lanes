import { useState } from 'react'
import { ChevronRightIcon, RefreshCwIcon } from 'lucide-react'
import { toast } from 'sonner'
import { useCompanion } from '@/app/companion'
import { HubProblem } from '@/components/app/hub-problem'
import { Fact, Page } from '@/components/app/page'
import { StateMark } from '@/components/app/state-mark'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import { ApiError, type HubState, type SourceCard, type SourceId, type SourceStatus } from '@/lib/api'
import { extraSentence, lastSyncPhrase, summarize } from '@/lib/sources'
import { cn } from '@/lib/utils'

export interface OpenIntent {
  /** The setting the API said needs filling in. */
  field: string
  message: string
  /** They were switching it on; saving finishes that. */
  wantOn: boolean
}

export function Sources({ onOpen }: { onOpen: (id: SourceId, intent?: OpenIntent) => void }) {
  const { api, status, sources, refresh, replaceCard } = useCompanion()
  const [busy, setBusy] = useState<string | null>(null)
  const [syncing, setSyncing] = useState(false)
  const anyOn = sources?.some((s) => s.on && s.offered !== false) ?? false

  async function toggle(card: SourceCard, on: boolean) {
    if (!api) return
    setBusy(card.id)
    try {
      replaceCard(await api.updateSource(card.id, { on }))
      void refresh()
    } catch (e) {
      if (e instanceof ApiError && e.field && on) {
        onOpen(card.id, { field: e.field, message: e.message, wantOn: true })
      } else {
        toast.error(e instanceof Error ? e.message : String(e))
      }
    } finally {
      setBusy(null)
    }
  }

  async function syncAll() {
    if (!api) return
    setSyncing(true)
    try {
      const result = await api.sync(null)
      if (result.ok) toast.success('Everything that’s on is synced.')
      else toast.error('Some sources didn’t sync. Their cards say why.')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e))
    } finally {
      setSyncing(false)
      void refresh()
    }
  }

  return (
    <Page
      title="Sources"
      description="Choose what this computer shares with your hub. Nothing is shared until you switch it on, and you can change your mind at any time."
      actions={
        <Button variant="outline" onClick={syncAll} disabled={!anyOn || syncing}>
          {syncing ? <Spinner data-icon="inline-start" /> : <RefreshCwIcon data-icon="inline-start" />}
          {syncing ? 'syncing' : 'sync now'}
        </Button>
      }
    >
      {status && <HubProblem hubState={status.hub_state} />}
      {!sources ? (
        <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading sources">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-40 w-full" />
          ))}
        </div>
      ) : (
        <ul className="flex flex-col gap-4">
          {sources.map((card) => (
            <li key={card.id}>
              <SourceCardView
                card={card}
                status={status?.sources.find((s) => s.id === card.id)}
                paired={status?.paired ?? false}
                hubState={status?.hub_state}
                busy={busy === card.id}
                onToggle={(on) => toggle(card, on)}
                onOpen={() => onOpen(card.id)}
              />
            </li>
          ))}
        </ul>
      )}
    </Page>
  )
}

/** What an off card says: that nothing is sent, or what it will need before it can run. */
function offNote(card: SourceCard): string {
  const missing = card.extras.find((x) => x.required && !x.installed)
  return missing ? extraSentence(missing.for, true, missing.bundled) : 'Off. Nothing from here is sent.'
}

function SourceCardView({
  card,
  status,
  paired,
  hubState,
  busy,
  onToggle,
  onOpen,
}: {
  card: SourceCard
  status: SourceStatus | undefined
  paired: boolean
  hubState?: HubState
  busy: boolean
  onToggle: (on: boolean) => void
  onOpen: () => void
}) {
  const summary = summarize(card, status, paired, hubState)
  const notOffered = summary.state === 'not-offered'
  const switchId = `switch-${card.id}`

  if (notOffered) {
    return (
      <Card size="sm" className="border-dashed bg-background" aria-label={`${card.name}, not offered by your hub`}>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2 text-muted-foreground">
            {card.name}
            {card.experimental && <Badge variant="outline">experimental</Badge>}
          </CardTitle>
          <CardDescription className="flex flex-col gap-1">
            <span className="flex items-center gap-2">
              <StateMark state="not-offered" />
              <span className="label">{summary.label}</span>
            </span>
            <span>{summary.detail}</span>
          </CardDescription>
        </CardHeader>
      </Card>
    )
  }

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onOpen}
            className="cursor-pointer text-left underline-offset-4 hover:underline"
          >
            {card.name}
          </button>
          {card.experimental && <Badge variant="outline">experimental</Badge>}
        </CardTitle>
        <CardDescription className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <StateMark state={summary.state} />
          <span className={cn('label', summary.state === 'needs' && 'text-destructive')}>{summary.label}</span>
          {card.on && lastSyncPhrase(status) ? <span className="label text-ink-3">{lastSyncPhrase(status)}</span> : null}
        </CardDescription>
        <CardAction className="flex items-center gap-2">
          {busy && <Spinner className="text-muted-foreground" />}
          <label htmlFor={switchId} className="sr-only">
            {card.name}: {card.on ? 'on' : 'off'}
          </label>
          <Switch id={switchId} checked={card.on} disabled={busy} onCheckedChange={onToggle} />
        </CardAction>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-2">
        <Fact label="What it reads">{card.reads}</Fact>
        <Fact label="What leaves this computer">{card.leaves}</Fact>
      </CardContent>
      <CardFooter className="justify-between gap-3">
        <p className={cn('min-w-0 text-small', summary.state === 'needs' ? 'text-destructive' : 'text-muted-foreground')}>
          {summary.detail ?? (card.on ? 'Syncs by itself while Lanes is running.' : offNote(card))}
        </p>
        <Button variant="outline" size="sm" onClick={onOpen} className="shrink-0" aria-label={`${card.name} settings`}>
          settings
          <ChevronRightIcon data-icon="inline-end" />
        </Button>
      </CardFooter>
    </Card>
  )
}
