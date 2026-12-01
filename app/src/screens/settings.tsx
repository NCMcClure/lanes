import { useEffect, useState, type ReactNode } from 'react'
import { UnplugIcon } from 'lucide-react'
import { toast } from 'sonner'
import { useCompanion } from '@/app/companion'
import { Page, Section } from '@/components/app/page'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import { ThemeToggle } from '@/components/ui/theme-toggle'
import { inTauri, startAtLogin } from '@/lib/shell'

export function SettingsScreen() {
  const { status } = useCompanion()

  return (
    <Page title="Settings" description="The hub this computer is paired with, and how the app behaves.">
      <Section title="Your hub">
        <Card size="sm" className="gap-0 py-0">
          <Row label="Paired with">
            <span className="font-mono text-small break-all text-foreground">{status?.hub ?? 'Not paired'}</span>
          </Row>
          <Row label="This computer’s name on the hub">
            <span className="font-mono text-small text-foreground">{status?.device ?? '…'}</span>
          </Row>
          {status?.user && (
            <Row label="Hub account">
              <span className="text-small text-foreground">{status.user}</span>
            </Row>
          )}
          <Row label="Unpair" hint="This computer stops syncing and forgets the hub.">
            <UnpairButton device={status?.device ?? null} />
          </Row>
        </Card>
      </Section>

      <Section title="This app">
        <Card size="sm" className="gap-0 py-0">
          <StartAtLogin />
          <Row label="Appearance" hint="Light or dark; it follows your computer until you choose.">
            <ThemeToggle />
          </Row>
        </Card>
      </Section>

      <Section title="About">
        <Card size="sm" className="gap-0 py-0">
          <Row label="Lanes app">
            <span className="font-mono text-small text-foreground">{__APP_VERSION__}</span>
          </Row>
          <Row label="Helper program">
            <span className="font-mono text-small text-foreground">{status?.version ?? '…'}</span>
          </Row>
        </Card>
      </Section>
    </Page>
  )
}

function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-solid border-rule px-4 py-3 first:border-t-0">
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="text-small font-medium text-foreground">{label}</span>
        {hint && <span className="text-small text-muted-foreground">{hint}</span>}
      </div>
      <div className="min-w-0">{children}</div>
    </div>
  )
}

function StartAtLogin() {
  const [on, setOn] = useState<boolean | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!inTauri) return
    startAtLogin
      .get()
      .then(setOn)
      .catch(() => setOn(false))
  }, [])

  async function change(next: boolean) {
    setBusy(true)
    try {
      await startAtLogin.set(next)
      setOn(next)
    } catch {
      toast.error('Your computer didn’t accept that change. Try again in a moment.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Row
      label="Start when I sign in"
      hint={
        inTauri
          ? 'Lanes starts quietly in the tray, so your sources keep syncing.'
          : 'Available in the desktop app.'
      }
    >
      <Switch
        aria-label="Start when I sign in"
        checked={on ?? false}
        disabled={!inTauri || on === null || busy}
        onCheckedChange={change}
      />
    </Row>
  )
}

function UnpairButton({ device }: { device: string | null }) {
  const { api, refresh } = useCompanion()
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)

  async function unpair() {
    if (!api) return
    setBusy(true)
    try {
      await api.unpair()
      setOpen(false)
      toast.success('This computer is unpaired.')
      await refresh()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <Button variant="destructive" onClick={() => setOpen(true)}>
        <UnplugIcon data-icon="inline-start" />
        unpair
      </Button>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Unpair this computer?</DialogTitle>
          <DialogDescription>
            It stops syncing at once and forgets how to reach your hub. Your settings here are kept, so pairing again
            later picks up where you left off.
          </DialogDescription>
        </DialogHeader>
        <p className="text-small text-muted-foreground">
          Your hub still lists this computer until whoever runs it removes it there, so ask them to remove
          {device ? (
            <>
              {' '}
              <span className="font-mono text-foreground">{device}</span>
            </>
          ) : (
            ' this computer'
          )}
          . What was already sent stays on the hub.
        </p>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline" disabled={busy}>
              keep it paired
            </Button>
          </DialogClose>
          <Button variant="destructive" onClick={unpair} disabled={busy}>
            {busy && <Spinner data-icon="inline-start" />}
            unpair
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
