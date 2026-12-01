"use client"

import * as React from "react"
import { cn } from "@/lib/utils"
import { Switch as SwitchPrimitive } from "radix-ui"

/**
 * shadcn's Switch (radix-lyra), finished to the house. On is the lit state in
 * both themes (owner ruling 2026-11-17): an ink-filled track, ink being light
 * in dark, with the thumb in the page tone. Off is the quiet one: a hairline
 * track with no face of its own and a thumb in the third ink, never the
 * brightest thing in the control. Square, never orange, sliding on the house
 * ease, with no focus style of its own. Disabled dims by colour and still
 * shows its state: on fills with the third ink, off keeps its hairline with a
 * thumb in the quiet line tone. On a coarse pointer its hit area is 44px tall.
 */
function Switch({
  className,
  size = "default",
  ...props
}: React.ComponentProps<typeof SwitchPrimitive.Root> & {
  size?: "sm" | "default"
}) {
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      data-size={size}
      className={cn(
        "peer group/switch relative inline-flex shrink-0 items-center border border-solid font-mono font-light lowercase transition-[background-color,border-color] after:absolute after:-inset-x-3 after:-inset-y-2 aria-invalid:border-destructive data-[size=default]:h-[18.4px] data-[size=default]:w-[32px] data-[size=sm]:h-[14px] data-[size=sm]:w-[24px] data-checked:border-primary data-checked:bg-primary data-unchecked:border-input data-unchecked:bg-transparent data-disabled:cursor-not-allowed data-disabled:data-checked:border-ink-3 data-disabled:data-checked:bg-ink-3 data-disabled:data-unchecked:border-border pointer-coarse:after:-inset-y-3.5",
        className
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        data-slot="switch-thumb"
        className="pointer-events-none block bg-background transition-[translate,background-color] group-data-[size=default]/switch:size-4 group-data-[size=sm]/switch:size-3 group-data-[size=default]/switch:data-checked:translate-x-[calc(100%-2px)] group-data-[size=sm]/switch:data-checked:translate-x-[calc(100%-2px)] group-data-[size=default]/switch:data-unchecked:translate-x-0 group-data-[size=sm]/switch:data-unchecked:translate-x-0 data-unchecked:bg-ink-3 data-disabled:data-unchecked:bg-input"
      />
    </SwitchPrimitive.Root>
  )
}

export { Switch }
