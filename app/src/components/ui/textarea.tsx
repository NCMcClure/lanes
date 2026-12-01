import * as React from "react"
import { cn } from "@/lib/utils"

/**
 * shadcn's Textarea (radix-lyra), finished to the house as the Input is: a
 * hairline box on no face of its own, square, flat, no focus style of its own,
 * typed text in Manrope keeping its case, disabled by colour. On a coarse
 * pointer its text is 17px so a phone does not zoom into it.
 */
function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "flex field-sizing-content min-h-16 w-full border border-solid border-input bg-transparent px-2.5 py-2 font-sans text-sm text-foreground transition-[color,background-color,border-color] placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:border-border disabled:bg-transparent disabled:text-ink-3 disabled:placeholder:text-ink-3 aria-invalid:border-destructive pointer-coarse:text-base",
        className
      )}
      {...props}
    />
  )
}

export { Textarea }
