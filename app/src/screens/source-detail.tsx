import { useEffect, useRef, useState } from 'react'
import { ArrowLeftIcon, ChevronDownIcon, ChevronRightIcon, LockIcon, PuzzleIcon, RefreshCwIcon, TriangleAlertIcon } from 'lucide-react'
import { toast } from 'sonner'
import { useCompanion } from '@/app/companion'
import { HubProblem } from '@/components/app/hub-problem'
import { Fact, Page, Section } from '@/components/app/page'
import { PreviewPanel } from '@/components/app/preview-panel'
import { SettingField } from '@/components/app/setting-field'
import { StateMark } from '@/components/app/state-mark'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { FieldGroup } from '@/components/ui/field'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import { ApiError, type FieldSpec, type Settings, type SourceCard, type SourceId } from '@/lib/api'
import { extraSentence, lastSyncPhrase, sentence, summarize } from '@/lib/sources'
import { cn } from '@/lib/utils'
import type { OpenIntent } from '@/screens/sources'

type Draft = Record<string, unknown>

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)
const isPrivacy = (f: FieldSpec) => f.key.startsWith('exclude')
const asObject = (v: unknown): Settings => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Settings) : {})

export function SourceDetail({ id, intent, onBack }: { id: SourceId; intent?: OpenIntent; onBack: () => void }) {
  const { sources, status } = useCompanion()
  const card = sources?.find((c) => c.id === id)

  return (
    <Page
      className="pb-0 max-md:pb-0"
      before={
        <div>
          <Button variant="ghost" size="sm" onClick={onBack} className="-ml-2.5">
            <ArrowLeftIcon data-icon="inline-start" />
            sources
          </Button>
        </div>
      }
      title={
        card ? (
          <span className="flex flex-wrap items-center gap-3">
            {card.name}
            {card.experimental && <Badge variant="outline">experimental</Badge>}
          </span>
        ) : (
          <Skeleton className="h-8 w-48" />
        )
      }
    >
      {card && status ? <Detail key={card.id} card={card} intent={intent} /> : <Skeleton className="h-64 w-full" />}
    </Page>
  )
}

function Detail({ card, intent }: { card: SourceCard; intent?: OpenIntent }) {
  const { api, status, refresh, replaceCard } = useCompanion()
  const [draft, setDraft] = useState<Draft>({})
  const [errors, setErrors] = useState<Record<string, string>>(intent ? { [intent.field]: intent.message } : {})
  const [formError, setFormError] = useState<string | null>(null)
  const [wantOn, setWantOn] = useState(intent?.wantOn ?? false)
  const [saving, setSaving] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [advanced, setAdvanced] = useState(false)
  const root = useRef<HTMLDivElement>(null)

  const sourceStatus = status?.sources.find((s) => s.id === card.id)
  const summary = summarize(card, sourceStatus, status?.paired ?? false, status?.hub_state)
  const dirty = Object.keys(draft).length > 0
  const tables = card.fields.filter((f) => f.type === 'table')
  const privacy = card.fields.filter((f) => f.type !== 'table' && isPrivacy(f))
  const plain = card.fields.filter((f) => f.type !== 'table' && !isPrivacy(f))
  const optionalExtras = card.extras.filter((x) => !x.required && !x.installed)
  // While it's on, the state above already says so.
  const requiredMissing = card.on ? [] : card.extras.filter((x) => x.required && !x.installed)

  // Bring the setting that needs attention into view.
  function reveal(field: string) {
    const inTable = tables.some((t) => t.fields?.some((f) => f.key === field))
    if (inTable) setAdvanced(true)
    window.setTimeout(() => {
      const el = root.current?.querySelector<HTMLElement>(`[data-field="${CSS.escape(field)}"]`)
      // Scroll only the content pane: scrollIntoView would move the whole window too.
      const pane = el?.closest<HTMLElement>('[data-slot=scroll-area-viewport]')
      if (el && pane) {
        const offset = el.getBoundingClientRect().top - pane.getBoundingClientRect().top
        pane.scrollTop += offset - pane.clientHeight / 3
      }
      el?.querySelector<HTMLElement>('input, button, textarea')?.focus({ preventScroll: true })
    }, 50)
  }

  useEffect(() => {
    if (intent) reveal(intent.field)
    // Only when the screen opens with something to fix.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function setValue(spec: FieldSpec, value: unknown, table?: FieldSpec) {
    setErrors(({ [spec.key]: _gone, ...rest }) => rest)
    setFormError(null)
    setDraft((old) => {
      const next = { ...old }
      if (table) {
        const saved = asObject(card.settings[table.key])[spec.key]
        const inner = { ...asObject(next[table.key]) }
        if (same(value, saved) || (value === null && saved === undefined)) delete inner[spec.key]
        else inner[spec.key] = value
        if (Object.keys(inner).length) next[table.key] = inner
        else delete next[table.key]
      } else {
        const saved = card.settings[spec.key]
        if (same(value, saved) || (value === null && saved === undefined)) delete next[spec.key]
        else next[spec.key] = value
      }
      return next
    })
  }

  function shown(spec: FieldSpec, table?: FieldSpec): { value: unknown; saved: unknown } {
    const savedGroup = table ? asObject(card.settings[table.key]) : card.settings
    const draftGroup = table ? asObject(draft[table.key]) : draft
    const saved = savedGroup[spec.key]
    if (spec.key in draftGroup) return { value: draftGroup[spec.key], saved }
    return { value: saved ?? spec.default, saved }
  }

  async function send(change: { on?: boolean; settings?: Settings }, done: string) {
    if (!api) return
    setSaving(true)
    setFormError(null)
    try {
      replaceCard(await api.updateSource(card.id, change))
      if (change.settings) setDraft({})
      setErrors({})
      if (change.on !== undefined) setWantOn(false)
      toast.success(done)
      void refresh()
    } catch (e) {
      if (e instanceof ApiError && e.field && e.field !== 'on' && e.field !== 'settings') {
        setErrors({ [e.field]: e.message })
        if (change.on) setWantOn(true)
        reveal(e.field)
      } else {
        setFormError(e instanceof Error ? e.message : String(e))
      }
    } finally {
      setSaving(false)
    }
  }

  function save() {
    const turnOn = wantOn && !card.on
    void send(
      { ...(dirty ? { settings: draft } : {}), ...(turnOn ? { on: true } : {}) },
      turnOn ? `${card.name} is on.` : 'Your changes are saved.',
    )
  }

  function toggle(on: boolean) {
    if (on) void send({ on: true, ...(dirty ? { settings: draft } : {}) }, `${card.name} is on.`)
    else void send({ on: false }, `${card.name} is off. Nothing more is sent from it.`)
  }

  async function syncNow() {
    if (!api) return
    setSyncing(true)
    try {
      const result = await api.sync(card.id)
      const mine = result.sources.find((s) => s.id === card.id)
      if (result.ok) toast.success(`${card.name} is synced.`)
      else toast.error(sentence(mine?.error ?? 'The sync didn’t work.'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e))
    } finally {
      setSyncing(false)
      void refresh()
    }
  }

  const field = (spec: FieldSpec, table?: FieldSpec) => {
    const { value, saved } = shown(spec, table)
    return (
      <SettingField
        key={spec.key}
        spec={spec}
        value={value}
        saved={saved}
        error={errors[spec.key]}
        onChange={(v) => setValue(spec, v, table)}
      />
    )
  }

  return (
    <div ref={root} className={cn('flex flex-col gap-8', !(dirty || wantOn || formError) && 'pb-8 max-md:pb-6')}>
      {/* State, the switch and sync */}
      <div className="-mt-2 flex flex-wrap items-center justify-between gap-4 border-y border-solid border-rule py-3">
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
          <StateMark state={summary.state} />
          <span className={cn('label', summary.state === 'needs' && 'text-destructive')}>{summary.label}</span>
          {card.on && lastSyncPhrase(sourceStatus) ? (
            <span className="label text-ink-3">{lastSyncPhrase(sourceStatus)}</span>
          ) : null}
        </div>
        <div className="flex items-center gap-3">
          <Button
            variant="outline"
            onClick={syncNow}
            disabled={!card.on || !status?.paired || syncing || saving || summary.state === 'not-offered'}
          >
            {syncing ? <Spinner data-icon="inline-start" /> : <RefreshCwIcon data-icon="inline-start" />}
            {syncing ? 'syncing' : 'sync now'}
          </Button>
          <div className="flex items-center gap-2">
            <label htmlFor="source-on" className="sr-only">
              {card.name}: {card.on ? 'on' : 'off'}
            </label>
            <Switch
              id="source-on"
              checked={card.on}
              disabled={saving || summary.state === 'not-offered'}
              onCheckedChange={toggle}
            />
          </div>
        </div>
      </div>

      {status && <HubProblem hubState={status.hub_state} />}
      {summary.detail && (summary.state === 'needs' || summary.state === 'not-offered') && (
        <Alert variant={summary.state === 'needs' ? 'destructive' : 'default'}>
          <TriangleAlertIcon />
          <AlertTitle>
            {summary.state === 'needs' ? 'This needs something before it can sync' : 'Your hub doesn’t offer this'}
          </AlertTitle>
          <AlertDescription>{summary.detail}</AlertDescription>
        </Alert>
      )}

      <Card size="sm">
        <CardContent className="grid gap-4 sm:grid-cols-2">
          <Fact label="What it reads">{card.reads}</Fact>
          <Fact label="What leaves this computer">{card.leaves}</Fact>
        </CardContent>
      </Card>

      {requiredMissing.length > 0 && (
        <Alert>
          <PuzzleIcon />
          <AlertTitle>Needs an extra part</AlertTitle>
          <AlertDescription>
            {requiredMissing.map((x) => (
              <p key={x.package}>{extraSentence(x.for, true, x.bundled)}</p>
            ))}
          </AlertDescription>
        </Alert>
      )}

      {optionalExtras.length > 0 && (
        <Alert>
          <PuzzleIcon />
          <AlertTitle>Optional parts</AlertTitle>
          <AlertDescription>
            {optionalExtras.map((x) => (
              <p key={x.package}>{extraSentence(x.for, false, x.bundled)}</p>
            ))}
          </AlertDescription>
        </Alert>
      )}

      {privacy.length > 0 && (
        <Section
          icon={<LockIcon />}
          title="What stays on this computer"
          description="Anything listed here is never sent to your hub, whatever else is switched on."
        >
          <Card size="sm">
            <CardContent>
              <FieldGroup>{privacy.map((f) => field(f))}</FieldGroup>
            </CardContent>
          </Card>
        </Section>
      )}

      {plain.length > 0 && (
        <Section title="Settings">
          <Card size="sm">
            <CardContent>
              <FieldGroup>{plain.map((f) => field(f))}</FieldGroup>
            </CardContent>
          </Card>
        </Section>
      )}

      {tables.map((table) => (
        <Section
          key={table.key}
          title={table.label}
          description="Most people never need these."
          actions={
            <Button variant="ghost" size="sm" aria-expanded={advanced} onClick={() => setAdvanced((a) => !a)}>
              {advanced ? 'hide' : 'show'}
              {advanced ? <ChevronDownIcon data-icon="inline-end" /> : <ChevronRightIcon data-icon="inline-end" />}
            </Button>
          }
        >
          {advanced && (
            <Card size="sm">
              <CardContent>
                <FieldGroup>{table.fields?.map((f) => field(f, table))}</FieldGroup>
              </CardContent>
            </Card>
          )}
        </Section>
      ))}

      {(card.id === 'notes' || card.id === 'history') && <PreviewPanel source={card.id as 'notes' | 'history'} dirty={dirty} />}

      {(dirty || wantOn || formError) && (
        <div className="sticky bottom-0 -mx-8 flex flex-wrap items-center justify-between gap-3 border-t border-solid border-line bg-background px-8 py-3 max-md:-mx-6 max-md:px-6">
          <p className={cn('min-w-0 text-small', formError ? 'text-destructive' : 'text-muted-foreground')} role={formError ? 'alert' : undefined}>
            {formError ??
              (wantOn && !card.on
                ? 'Fill in what’s marked, then save to switch this on.'
                : 'You have changes that aren’t saved yet.')}
          </p>
          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              disabled={saving}
              onClick={() => {
                setDraft({})
                setErrors({})
                setFormError(null)
                setWantOn(false)
              }}
            >
              discard
            </Button>
            <Button onClick={save} disabled={saving || (!dirty && !(wantOn && !card.on))}>
              {saving && <Spinner data-icon="inline-start" />}
              {wantOn && !card.on ? 'save and switch on' : 'save changes'}
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
