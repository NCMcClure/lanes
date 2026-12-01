import { CloudOffIcon, UnplugIcon } from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import type { HubState } from '@/lib/api'
import { hubProblem } from '@/lib/sources'

/** Said once at the top when the last call to the hub failed for a hub-wide reason. */
export function HubProblem({ hubState }: { hubState: HubState }) {
  const problem = hubProblem(hubState)
  if (problem === 'unreachable') {
    return (
      <Alert>
        <CloudOffIcon />
        <AlertTitle>Your hub can’t be reached right now</AlertTitle>
        <AlertDescription>
          Lanes keeps trying by itself. Check this computer is online; if it is, the hub may be down for a while.
        </AlertDescription>
      </Alert>
    )
  }
  if (problem === 'unknown-device') {
    return (
      <Alert variant="destructive">
        <UnplugIcon />
        <AlertTitle>Your hub no longer knows this computer</AlertTitle>
        <AlertDescription>
          It may have been removed on the hub. Unpair it in Settings, then pair again with a new link from whoever runs
          your hub.
        </AlertDescription>
      </Alert>
    )
  }
  return null
}
