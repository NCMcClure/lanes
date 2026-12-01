import * as React from "react"
import { cn } from "@/lib/utils"

/**
 * shadcn's Input (radix-lyra), finished to the house: a hairline box on no
 * face of its own, square, flat, with no focus style of its own (house.css
 * draws the one ring). What is typed is Manrope and keeps its case; the file
 * button is a lowercase mono control. Disabled is by colour, not a
 * translucent face. On a coarse pointer it is 44px tall, at 17px so a phone
 * does not zoom into it; a mouse keeps upstream's size.
 */
function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(
        "h-8 w-full min-w-0 border border-solid border-input bg-transparent px-2.5 py-1 font-sans text-sm text-foreground transition-[color,background-color,border-color] file:inline-flex file:h-6 file:border-0 file:bg-transparent file:font-mono file:text-label file:font-light file:tracking-label file:lowercase file:text-foreground placeholder:text-muted-foreground disabled:pointer-events-none disabled:cursor-not-allowed disabled:border-border disabled:bg-transparent disabled:text-ink-3 disabled:placeholder:text-ink-3 aria-invalid:border-destructive pointer-coarse:min-h-11 pointer-coarse:text-base",
        className
      )}
      {...props}
    />
  )
}

export { Input }
