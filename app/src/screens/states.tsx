/** The screens shown before there is a companion to talk to. */
import { useId, useState, type FormEvent } from 'react'
import { PlugZapIcon, RotateCwIcon } from 'lucide-react'
import { useCompanion } from '@/app/companion'
import { LanesMark } from '@/components/app/brand'
import { Button } from '@/components/ui/button'
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Field, FieldDescription, FieldError, FieldLabel } from '@/components/ui/field'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import { inTauri, parseConnectionLine } from '@/lib/shell'

function Centered({ children }: { children: React.ReactNode }) {
  return <div className="flex min-h-svh items-center justify-center p-6">{children}</div>
}

export function Connecting() {
  return (
    <Centered>
      <div className="flex flex-col items-center gap-4" role="status">
        <LanesMark className="size-10" />
        <p className="flex items-center gap-2 text-small text-muted-foreground">
          <Spinner />
          Starting Lanes
        </p>
      </div>
    </Centered>
  )
}

export function Down({ message }: { message: string }) {
  const { retry, connectTo } = useCompanion()
  return (
    <Centered>
      <Empty className="max-w-md">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <PlugZapIcon />
          </EmptyMedia>
          <EmptyTitle>Lanes can’t reach its helper</EmptyTitle>
          <EmptyDescription>
            {message}{' '}
            {inTauri
              ? 'The helper is the part of Lanes that reads your sources and talks to your hub.'
              : 'Check the companion is still running.'}
          </EmptyDescription>
        </EmptyHeader>
        <EmptyContent className="flex-row justify-center">
          <Button onClick={retry}>
            <RotateCwIcon data-icon="inline-start" />
            try again
          </Button>
          {!inTauri && (
            <Button variant="outline" onClick={() => connectTo(null)}>
              connect to another
            </Button>
          )}
        </EmptyContent>
      </Empty>
    </Centered>
  )
}

/**
 * Development only: in a browser there is no shell to start the companion, so point the page
 * at one that is already running. Start it with the dev origin allowed:
 * `LANES_COMPANION_DEV=1 lanes-companion serve-ui`, then paste the line it prints.
 */
export function DevConnect() {
  const { connectTo } = useCompanion()
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const id = useId()

  function submit(e: FormEvent) {
    e.preventDefault()
    const connection = parseConnectionLine(text)
    if (!connection) {
      setError('Paste the whole line the companion printed, such as {"port": 51234, "token": "..."}.')
      return
    }
    connectTo(connection)
  }

  return (
    <Centered>
      <form onSubmit={submit} className="flex w-full max-w-lg flex-col gap-6" noValidate>
        <div className="flex flex-col gap-3">
          <span className="label">development</span>
          <h1 className="text-h2 leading-tight font-medium tracking-head">Connect to a running companion</h1>
          <p className="text-small text-muted-foreground">
            In the desktop app this happens by itself. In a browser, start a companion that accepts this page and paste
            the one line it prints first:
          </p>
          <pre className="overflow-x-auto border border-solid border-border bg-card px-3 py-2 font-mono text-label text-foreground">
            LANES_COMPANION_DEV=1 lanes-companion serve-ui
          </pre>
          <p className="text-small text-muted-foreground">
            Or set VITE_COMPANION_PORT and VITE_COMPANION_TOKEN before <span className="font-mono">npm run dev</span>.
          </p>
        </div>
        <Field data-invalid={error ? true : undefined}>
          <FieldLabel htmlFor={id}>The line it printed</FieldLabel>
          <Textarea
            id={id}
            rows={2}
            value={text}
            spellCheck={false}
            className="font-mono"
            placeholder='{"port": 51234, "token": "..."}'
            aria-invalid={error ? true : undefined}
            onChange={(e) => {
              setText(e.target.value)
              setError(null)
            }}
          />
          {error ? <FieldError>{error}</FieldError> : <FieldDescription>It is kept for this tab only.</FieldDescription>}
        </Field>
        <div>
          <Button type="submit" disabled={!text.trim()}>
            connect
          </Button>
        </div>
      </form>
    </Centered>
  )
}
