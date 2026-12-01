import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"
import { Slot } from "radix-ui"

/**
 * shadcn's Badge (radix-lyra), finished to the house: a small lowercase mono
 * word in a square hairline box, flat. Upstream's variants stay; each is a
 * solid face or a hairline, never a tint: destructive is accent-ink as a line
 * and its word on the panel, not a red wash. As a link it answers a hover the
 * way the house Button does. A badge never grows past its container: a long
 * one is cut at the edge rather than pushing the page sideways.
 */
const badgeVariants = cva(
  "group/badge inline-flex h-5 w-fit max-w-full shrink-0 items-center justify-center gap-1 overflow-hidden border border-solid border-transparent px-2 py-0.5 font-mono text-label leading-none font-light tracking-label lowercase whitespace-nowrap transition-[color,background-color,border-color] has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 aria-invalid:border-destructive [&>svg]:pointer-events-none [&>svg]:size-3!",
  {
    variants: {
      variant: {
        default:
          "border-primary bg-primary text-primary-foreground [a]:hover:border-muted-foreground [a]:hover:bg-muted-foreground",
        secondary:
          "bg-secondary text-secondary-foreground [a]:hover:bg-deeper",
        destructive:
          "border-destructive bg-transparent text-destructive [a]:hover:bg-destructive [a]:hover:text-primary-foreground",
        outline:
          "border-border bg-transparent text-foreground [a]:hover:border-line [a]:hover:bg-accent",
        ghost:
          "bg-transparent text-muted-foreground hover:bg-accent hover:text-foreground",
        link: "bg-transparent text-foreground underline-offset-4 hover:underline",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
)

function Badge({
  className,
  variant = "default",
  asChild = false,
  ...props
}: React.ComponentProps<"span"> &
  VariantProps<typeof badgeVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "span"

  return (
    <Comp
      data-slot="badge"
      data-variant={variant}
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    />
  )
}

export { Badge, badgeVariants }
