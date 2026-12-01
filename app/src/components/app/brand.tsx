import { cn } from '@/lib/utils'

/** The Lanes mark: three parallel lanes, the middle one lit. Drawn in the current theme's tokens. */
export function LanesMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 1024 1024" aria-hidden="true" className={cn('size-6 shrink-0', className)}>
      <rect width="1024" height="1024" className="fill-foreground" />
      <rect x="232" y="300" width="136" height="484" className="fill-background" />
      <rect x="444" y="200" width="136" height="484" className="fill-signal" />
      <rect x="656" y="380" width="136" height="444" className="fill-background" />
    </svg>
  )
}

export function Wordmark() {
  return (
    <div className="flex items-center gap-2.5">
      <LanesMark />
      <span className="text-h3 leading-none font-medium tracking-head">Lanes</span>
    </div>
  )
}
