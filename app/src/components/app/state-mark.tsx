import type { SourceState } from '@/lib/sources'
import { cn } from '@/lib/utils'

/**
 * A small square that says a source's state at a glance, by ink and fill rather than by hue:
 * on is filled ink, waiting a hollow ink square, off a quiet hairline, needing something the
 * destructive ink, not offered a dashed hairline. The words beside it carry the meaning.
 */
export function StateMark({ state, className }: { state: SourceState; className?: string }) {
  return (
    <span
      aria-hidden="true"
      data-state={state}
      className={cn(
        'inline-block size-2 shrink-0 border border-solid',
        state === 'on' && 'border-foreground bg-foreground',
        state === 'waiting' && 'border-foreground',
        state === 'off' && 'border-border',
        state === 'needs' && 'border-destructive bg-destructive',
        state === 'not-offered' && 'border-dashed border-border',
        className,
      )}
    />
  )
}
