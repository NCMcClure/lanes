import { useId, useState, type FormEvent } from 'react'
import { ArrowRightIcon, ShieldCheckIcon } from 'lucide-react'
import { toast } from 'sonner'
import { useCompanion } from '@/app/companion'
import { LanesMark } from '@/components/app/brand'
import { Button } from '@/components/ui/button'
import { Field, FieldDescription, FieldError, FieldLabel } from '@/components/ui/field'
import { Separator } from '@/components/ui/separator'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import { ThemeToggle } from '@/components/ui/theme-toggle'
import { ApiError } from '@/lib/api'

/** The first screen: paste a pairing link and this computer is connected to its hub. */
export function Welcome() {
  const { api, refresh, sources } = useCompanion()
  const [link, setLink] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const id = useId()

  async function pair(e: FormEvent) {
    e.preventDefault()
    if (!api || !link.trim()) return
    setBusy(true)
    setError(null)
    try {
      const result = await api.pair(link)
      const names = (sources ?? []).filter((s) => result.offered.includes(s.id)).map((s) => s.name)
      toast.success('This computer is paired.', {
        description: names.length
          ? `Your hub offers ${names.join(', ')}. Switch on the ones you want.`
          : 'Your hub doesn’t offer anything from this computer yet.',
      })
      await refresh()
    } catch (err) {
      setError(err instanceof ApiError || err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-svh flex-col">
      <div className="flex items-center justify-end px-6 pt-4">
        <ThemeToggle />
      </div>
      <main className="mx-auto flex w-full max-w-xl flex-1 flex-col justify-center gap-8 px-6 pb-12">
        <div className="flex flex-col gap-5">
          <LanesMark className="size-10" />
          <div className="flex flex-col gap-3">
            <h1 className="text-h2 leading-tight font-medium tracking-head">Connect this computer to your Lanes hub</h1>
            <p className="text-body leading-body text-muted-foreground">
              Lanes lets Claude use things that live on this computer, such as a notes folder, by sending them to your
              hub. Pairing links this computer to that hub. You choose what it shares afterwards, one thing at a time.
            </p>
          </div>
        </div>

        <form onSubmit={pair} className="flex flex-col gap-4" noValidate>
          <Field data-invalid={error ? true : undefined}>
            <FieldLabel htmlFor={id}>Pairing link</FieldLabel>
            <Textarea
              id={id}
              value={link}
              rows={2}
              spellCheck={false}
              autoFocus
              placeholder="Paste the link you were given here"
              className="min-h-14 resize-none font-mono break-all"
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? `${id}-error` : `${id}-help`}
              onChange={(e) => {
                setLink(e.target.value)
                setError(null)
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  e.currentTarget.form?.requestSubmit()
                }
              }}
            />
            {error ? (
              <FieldError id={`${id}-error`}>{error}</FieldError>
            ) : (
              <FieldDescription id={`${id}-help`}>
                It starts with https:// or lanes://. Pasting a whole message that contains it works too.
              </FieldDescription>
            )}
          </Field>
          <div>
            <Button type="submit" variant="signal" size="lg" disabled={busy || !link.trim()}>
              {busy ? <Spinner data-icon="inline-start" /> : null}
              {busy ? 'pairing' : 'pair this computer'}
              {!busy && <ArrowRightIcon data-icon="inline-end" />}
            </Button>
          </div>
        </form>

        <div className="flex gap-3 border border-solid border-border bg-card p-4">
          <ShieldCheckIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <div className="flex flex-col gap-1 text-small">
            <p className="font-medium text-foreground">This computer only ever calls out; nothing can reach in.</p>
            <p className="text-muted-foreground">
              Pairing opens nothing on this computer. Nothing is shared until you switch it on, and you can see what would
              be sent before it leaves.
            </p>
          </div>
        </div>

        <Separator />

        <div className="flex flex-col gap-1.5 text-small">
          <h2 className="font-medium text-foreground">No link?</h2>
          <p className="text-muted-foreground">
            Lanes needs a hub: a small server that keeps what this computer sends so Claude can use it. If someone set up
            Lanes for you, ask them for a pairing link; whoever runs your hub can make one in a minute. Each link works
            once, for a short time.
          </p>
        </div>
      </main>
    </div>
  )
}
