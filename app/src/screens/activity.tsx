import { useEffect, useRef, useState } from 'react'
import { useCompanion } from '@/app/companion'
import { Page, Section } from '@/components/app/page'
import { StateMark } from '@/components/app/state-mark'
import { Card } from '@/components/ui/card'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Skeleton } from '@/components/ui/skeleton'
import type { LogPage } from '@/lib/api'
import { countsInWords, lastSyncPhrase, sentence, summarize } from '@/lib/sources'
import { cn } from '@/lib/utils'

const LOG_POLL_MS = 3000
const KEEP_LINES = 500

export function Activity() {
  const { status, sources } = useCompanion()
  const paired = status?.paired ?? false

  return (
    <Page title="Activity" description="When each source last synced and how it went, and what Lanes has been doing.">
      <Section title="Last sync">
        {!status || !sources ? (
          <Skeleton className="h-48 w-full" />
        ) : (
          <Card size="sm" className="gap-0 py-0">
            <ul>
              {sources.map((card) => {
                const s = status.sources.find((x) => x.id === card.id)
                const summary = summarize(card, s, paired, status.hub_state)
                const counts = s && card.on ? countsInWords(s.counts, card.count_labels) : []
                return (
                  <li key={card.id} className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 border-t border-solid border-rule px-4 py-3 first:border-t-0">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <StateMark state={summary.state} />
                      <span className={cn('text-small font-medium', summary.state === 'off' || summary.state === 'not-offered' ? 'text-muted-foreground' : 'text-foreground')}>
                        {card.name}
                      </span>
                    </div>
                    <span className="label text-right">{(card.on && lastSyncPhrase(s)) || summary.label}</span>
                    {card.on && (s?.ok === false || counts.length > 0) && (
                      <div className="col-span-2 pl-4.5 text-small">
                        {s?.ok === false ? (
                          <span className={summary.state === 'needs' ? 'text-destructive' : 'text-muted-foreground'}>
                            {summary.detail ?? sentence(s.error ?? 'The last sync didn’t work.')}
                          </span>
                        ) : (
                          <span className="text-muted-foreground">
                            {counts.map(([word, n]) => `${n.toLocaleString()} ${word}`).join(' · ')}
                          </span>
                        )}
                      </div>
                    )}
                  </li>
                )
              })}
            </ul>
          </Card>
        )}
      </Section>
      <Log />
    </Page>
  )
}

function Log() {
  const { api } = useCompanion()
  const [lines, setLines] = useState<LogPage['lines'] | null>(null)
  const [error, setError] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const pinned = useRef(true) // follow new lines while the reader is at the bottom

  useEffect(() => {
    if (!api) return
    let last = 0
    let stopped = false
    let timer = 0
    async function poll() {
      try {
        const page = await api!.log(last)
        if (stopped) return
        last = page.last
        setError(false)
        setLines((old) => [...(old ?? []), ...page.lines].slice(-KEEP_LINES))
      } catch {
        if (!stopped) setError(true)
      }
      if (!stopped) timer = window.setTimeout(poll, LOG_POLL_MS)
    }
    void poll()
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [api])

  useEffect(() => {
    const el = box.current
    if (el && pinned.current) el.scrollTop = el.scrollHeight
  }, [lines])

  return (
    <Section title="Log" description="The latest lines, newest at the bottom. Times are this computer’s.">
      {lines === null && !error ? (
        <Skeleton className="h-56 w-full" />
      ) : lines && lines.length > 0 ? (
        <div
          ref={box}
          tabIndex={0}
          role="log"
          aria-label="Activity log"
          aria-live="polite"
          onScroll={(e) => {
            const el = e.currentTarget
            pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24
          }}
          className="max-h-80 min-h-40 overflow-y-auto border border-solid border-border bg-card px-4 py-3"
        >
          {lines.map((line) => (
            <p key={line.n} className="font-mono text-label leading-relaxed break-words text-muted-foreground">
              {line.text}
            </p>
          ))}
        </div>
      ) : (
        <Empty className="border border-dashed">
          <EmptyHeader>
            <EmptyTitle>Nothing has happened yet</EmptyTitle>
            <EmptyDescription>
              {error ? 'The log couldn’t be read just now; it will try again by itself.' : 'Lines appear here as Lanes syncs.'}
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}
    </Section>
  )
}
