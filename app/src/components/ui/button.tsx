import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"
import { Slot } from "radix-ui"

/**
 * shadcn's Button (radix-lyra), finished to the house: a hairline box with a
 * lowercase mono word in it, square, flat, with no focus style of its own
 * (house.css draws the one ring). Upstream's variants and sizes stay, so a
 * variant written against shadcn compiles; the portfolio's pending and signal
 * join them. No variant is the filled primary, as upstream (owner ruling
 * 2026-11-17); outline is asked for by name. Disabled is by colour, not opacity.
 * On a coarse pointer every size, the square icon sizes too, is at least 44px
 * each way, as a finger needs; a mouse keeps upstream's heights. The default
 * size, and lg, take the portfolio card-table Button's padding (owner ruling
 * 2026-11-17): 12px each side, 16px on a coarse pointer, an 8px gap, and
 * the icon side one step in (10px, 14px on a coarse pointer); xs, sm and the
 * icon sizes keep upstream's.
 */
const buttonVariants = cva(
  "group/button inline-flex shrink-0 cursor-pointer items-center justify-center border border-solid border-transparent bg-clip-padding font-mono text-label leading-none font-light tracking-label lowercase whitespace-nowrap transition-[color,background-color,border-color] select-none active:not-aria-[haspopup]:translate-y-px disabled:pointer-events-none disabled:bg-transparent disabled:text-ink-3 aria-disabled:cursor-default aria-invalid:border-destructive [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4 pointer-coarse:min-h-11 pointer-coarse:min-w-11",
  {
    variants: {
      variant: {
        default:
          "border-primary bg-primary text-primary-foreground hover:border-muted-foreground hover:bg-muted-foreground disabled:border-border",
        outline:
          "border-border bg-transparent text-muted-foreground hover:border-line hover:bg-accent hover:text-foreground active:bg-deeper aria-expanded:bg-accent aria-expanded:text-foreground",
        secondary:
          "bg-secondary text-secondary-foreground hover:bg-deeper aria-expanded:bg-deeper",
        ghost:
          "bg-transparent text-muted-foreground hover:bg-accent hover:text-foreground aria-expanded:bg-accent aria-expanded:text-foreground",
        destructive:
          "border-destructive bg-transparent text-destructive hover:bg-destructive hover:text-primary-foreground disabled:border-border",
        /** Transparent said out loud: without Preflight a bare button keeps the browser's grey face. */
        link: "bg-transparent text-foreground underline-offset-4 hover:underline",
        /** Waiting for something before it can be pressed: a dashed outline, as an empty slot is, that does not answer a hover. */
        pending: "border-dashed border-border bg-transparent text-muted-foreground",
        /** Ready, and the one thing to look at now: the house accent, filled. */
        signal:
          "border-signal bg-signal text-signal-foreground hover:border-line disabled:border-border",
      },
      size: {
        default:
          "h-8 gap-2 px-3 has-data-[icon=inline-end]:pr-2.5 has-data-[icon=inline-start]:pl-2.5 pointer-coarse:px-4 pointer-coarse:has-data-[icon=inline-end]:pr-3.5 pointer-coarse:has-data-[icon=inline-start]:pl-3.5",
        xs: "h-6 gap-1 px-2 has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3",
        sm: "h-7 gap-1 px-2.5 has-data-[icon=inline-end]:pr-1.5 has-data-[icon=inline-start]:pl-1.5 [&_svg:not([class*='size-'])]:size-3.5",
        lg: "h-9 gap-2 px-3 has-data-[icon=inline-end]:pr-2.5 has-data-[icon=inline-start]:pl-2.5 pointer-coarse:px-4 pointer-coarse:has-data-[icon=inline-end]:pr-3.5 pointer-coarse:has-data-[icon=inline-start]:pl-3.5",
        icon: "size-8",
        "icon-xs": "size-6 [&_svg:not([class*='size-'])]:size-3",
        "icon-sm": "size-7",
        "icon-lg": "size-9",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
  }) {
  const Comp = asChild ? Slot.Root : "button"

  return (
    <Comp
      data-slot="button"
      data-variant={variant}
      data-size={size}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
