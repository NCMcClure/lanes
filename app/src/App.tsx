import { useEffect, useState, type ReactNode } from 'react'
import { ActivityIcon, LayersIcon, Settings2Icon } from 'lucide-react'
import { toast } from 'sonner'
import { CompanionProvider, useCompanion } from '@/app/companion'
import { Wordmark } from '@/components/app/brand'
import { Button } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import { hostOf, hubProblem } from '@/lib/sources'
import { TRAY_SYNC, onShellEvent } from '@/lib/shell'
import { cn } from '@/lib/utils'
import { Activity } from '@/screens/activity'
import { SettingsScreen } from '@/screens/settings'
import { SourceDetail } from '@/screens/source-detail'
import { Sources, type OpenIntent } from '@/screens/sources'
import { Connecting, DevConnect, Down } from '@/screens/states'
import { Welcome } from '@/screens/welcome'

type View =
  | { name: 'sources' }
  | { name: 'source'; id: string; intent?: OpenIntent }
  | { name: 'activity' }
  | { name: 'settings' }

export default function App() {
  return (
    <CompanionProvider>
      <Screens />
    </CompanionProvider>
  )
}

function Screens() {
  const { phase, status } = useCompanion()

  // The tray's "Sync now" runs in the shell; say how it went if the window is open.
  useEffect(() => {
    let stop = () => {}
    void onShellEvent<number>(TRAY_SYNC, (code) => {
      if (code === 200) toast.success('Everything that’s on is synced.')
      else if (code === 409) toast.error('This computer isn’t paired with a hub yet.')
      else toast.error('The sync didn’t finish. The Activity page says why.')
    }).then((unlisten) => (stop = unlisten))
    return () => stop()
  }, [])

  if (phase.kind === 'need-dev') return <DevConnect />
  if (phase.kind === 'down') return <Down message={phase.message} />
  if (phase.kind === 'connecting' || !status) return <Connecting />
  if (!status.paired) return <Welcome />
  return <Paired />
}

function Paired() {
  const [view, setView] = useState<View>({ name: 'sources' })
  const section = view.name === 'source' ? 'sources' : view.name

  let screen: ReactNode
  if (view.name === 'source') {
    screen = <SourceDetail id={view.id} intent={view.intent} onBack={() => setView({ name: 'sources' })} />
  } else if (view.name === 'activity') {
    screen = <Activity />
  } else if (view.name === 'settings') {
    screen = <SettingsScreen />
  } else {
    screen = <Sources onOpen={(id, intent) => setView({ name: 'source', id, intent })} />
  }

  return (
    <div className="flex h-svh overflow-hidden">
      <aside className="flex w-52 shrink-0 flex-col border-r border-solid border-rule bg-background max-md:w-44">
        <div className="px-5 pt-6 pb-8">
          <Wordmark />
        </div>
        <nav aria-label="Main" className="flex flex-col gap-0.5 px-3">
          <NavItem current={section === 'sources'} onClick={() => setView({ name: 'sources' })} icon={<LayersIcon />}>
            sources
          </NavItem>
          <NavItem current={section === 'activity'} onClick={() => setView({ name: 'activity' })} icon={<ActivityIcon />}>
            activity
          </NavItem>
          <NavItem current={section === 'settings'} onClick={() => setView({ name: 'settings' })} icon={<Settings2Icon />}>
            settings
          </NavItem>
        </nav>
        <HubFooter />
      </aside>
      <ScrollArea className="h-svh min-w-0 flex-1" key={view.name === 'source' ? `source-${view.id}` : view.name}>
        <main>{screen}</main>
      </ScrollArea>
    </div>
  )
}

function NavItem({ current, onClick, icon, children }: { current: boolean; onClick: () => void; icon: ReactNode; children: ReactNode }) {
  return (
    <Button
      variant="ghost"
      onClick={onClick}
      aria-current={current ? 'page' : undefined}
      className={cn('h-9 justify-start gap-2.5 border-l border-l-transparent px-3', current && 'border-l-line bg-accent text-foreground')}
    >
      <span className="[&_svg]:size-4" aria-hidden="true">
        {icon}
      </span>
      {children}
    </Button>
  )
}

/** Which hub, and whether it's answering, at the foot of the side bar. */
function HubFooter() {
  const { status } = useCompanion()
  if (!status) return null
  const problem = hubProblem(status.hub_state)
  return (
    <div className="mt-auto flex flex-col gap-1 border-t border-solid border-rule px-5 py-4">
      <span className="label">paired with</span>
      <span className="truncate font-mono text-label text-foreground" title={status.hub ?? undefined}>
        {hostOf(status.hub)}
      </span>
      <span className={cn('flex items-center gap-1.5 text-label', problem ? 'text-destructive' : 'text-muted-foreground')}>
        <span
          aria-hidden="true"
          className={cn('inline-block size-1.5', problem ? 'bg-destructive' : 'bg-foreground')}
        />
        {problem === 'unreachable' ? 'can’t reach it right now' : problem === 'unknown-device' ? 'doesn’t know this computer' : status.hub_state === 'ok' ? 'connected' : 'not checked yet'}
      </span>
    </div>
  )
}
