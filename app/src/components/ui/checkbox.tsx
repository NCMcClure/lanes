import * as React from "react"
import { cn } from "@/lib/utils"
import { Checkbox as CheckboxPrimitive } from "radix-ui"

import { CheckIcon } from "lucide-react"

/**
 * shadcn's Checkbox (radix-lyra), finished to the house: a square hairline
 * box that fills with ink when checked (never the orange), with no focus
 * style of its own. Disabled is by colour: the edge goes quiet, a checked one
 * fills with the third ink, never a translucent box. On a coarse pointer its
 * hit area grows to 44px each way around the same 16px box.
 */
function Checkbox({
  className,
  ...props
}: React.ComponentProps<typeof CheckboxPrimitive.Root>) {
  return (
    <CheckboxPrimitive.Root
      data-slot="checkbox"
      className={cn(
        "peer relative flex size-4 shrink-0 items-center justify-center border border-solid border-input font-mono font-light lowercase transition-[color,background-color,border-color] after:absolute after:-inset-x-3 after:-inset-y-2 disabled:cursor-not-allowed disabled:border-border disabled:text-ink-3 aria-invalid:border-destructive aria-invalid:aria-checked:border-primary data-checked:border-primary data-checked:bg-primary data-checked:text-primary-foreground disabled:data-checked:border-ink-3 disabled:data-checked:bg-ink-3 pointer-coarse:after:-inset-3.5",
        className
      )}
      {...props}
    >
      <CheckboxPrimitive.Indicator
        data-slot="checkbox-indicator"
        className="grid place-content-center text-current transition-none [&>svg]:size-3.5"
      >
        <CheckIcon />
      </CheckboxPrimitive.Indicator>
    </CheckboxPrimitive.Root>
  )
}

export { Checkbox }
