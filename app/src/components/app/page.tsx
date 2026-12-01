import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** A screen's frame: a heading, one line under it, actions to the right, and the content. */
export function Page({
  title,
  description,
  actions,
  before,
  children,
  className,
}: {
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
  /** Above the heading, such as a way back. */
  before?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <div className={cn('mx-auto flex w-full max-w-3xl flex-col gap-6 px-8 py-8 max-md:px-6 max-md:py-6', className)}>
      {before}
      <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="flex min-w-0 flex-col gap-1.5">
          <h1 className="text-h2 leading-tight font-medium tracking-head">{title}</h1>
          {description && <p className="max-w-xl text-small text-muted-foreground">{description}</p>}
        </div>
        {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
      </header>
      {children}
    </div>
  )
}

/** A titled group within a screen. */
export function Section({
  title,
  description,
  icon,
  actions,
  children,
  className,
}: {
  title: ReactNode
  description?: ReactNode
  icon?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={cn('flex flex-col gap-3', className)}>
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div className="flex flex-col gap-1">
          <h2 className="flex items-center gap-2 text-body leading-tight font-medium tracking-head [&_svg]:size-4 [&_svg]:text-muted-foreground">
            {icon}
            {title}
          </h2>
          {description && <p className="max-w-xl text-small text-muted-foreground">{description}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  )
}

/** A label above a short piece of text, as in "what it reads". */
export function Fact({ label, children, className }: { label: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cn('flex min-w-0 flex-col gap-1', className)}>
      <span className="label">{label}</span>
      <div className="text-small text-muted-foreground">{children}</div>
    </div>
  )
}
