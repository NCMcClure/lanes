"use client"

import * as React from "react"
import { cn } from "@/lib/utils"
import { Toaster as Sonner, type ToasterProps } from "sonner"

import { buttonVariants } from "@/components/ui/button"
import { CircleCheckIcon, InfoIcon, Loader2Icon, OctagonXIcon, TriangleAlertIcon } from "lucide-react"

/**
 * shadcn's Sonner (radix-lyra), finished to the house. Upstream reads the
 * theme from next-themes; the house reads it from the `.dark` class on
 * <html> that its own theme lib sets, and follows it when it changes.
 *
 * Toasts are unstyled by sonner and drawn here by class: the panel face on a
 * strong hairline, square and flat, Manrope at the small size, the
 * description in the second ink; the action is the filled house Button, the
 * cancel and the close control the outline one, each a lowercase mono word.
 * Sonner's own stylesheet is unlayered, so it outweighs any utility on what
 * it sets; the few classes that must beat it are marked `!`. They put its
 * curves on the house ease and its font and dark-theme colours back to the
 * house's. A toast arrives and leaves by fading in place, not by sliding in.
 * Sonner's colour variables (and rich colours with them) are set to house
 * tokens, and a toast's own style takes away the shadow sonner draws round
 * a focused toast: styles, the one place this finish leaves classes, since
 * no class may carry a focus style. Sonner also takes the outline off a
 * toast, and with it the house's ring: one named string hands the exact
 * house ring back to a focused toast (the one exception in
 * test/gate-allow.json). Unstyled, sonner leaves the buttons inside a toast
 * alone, so they keep the ring house.css gives every control.
 */
function subscribeToTheme(onChange: () => void) {
  const observer = new MutationObserver(onChange)
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["class"],
  })
  return () => observer.disconnect()
}

const themeNow = (): ToasterProps["theme"] =>
  document.documentElement.classList.contains("dark") ? "dark" : "light"

const Toaster = ({ ...props }: ToasterProps) => {
  const theme = React.useSyncExternalStore(
    subscribeToTheme,
    themeNow,
    () => "light" as const
  )

  return (
    <Sonner
      theme={theme}
      className="group font-sans! ease-out!"
      icons={{
        success: <CircleCheckIcon className="size-4" />,
        info: <InfoIcon className="size-4" />,
        warning: <TriangleAlertIcon className="size-4" />,
        error: <OctagonXIcon className="size-4" />,
        loading: <Loader2Icon className="size-4 animate-spin" />,
      }}
      style={
        {
          "--normal-bg": "var(--house-panel)",
          "--normal-text": "var(--house-ink)",
          "--normal-border": "var(--house-line)",
          "--normal-bg-hover": "var(--house-sunk)",
          "--normal-border-hover": "var(--house-line)",
          "--success-bg": "var(--house-panel)",
          "--success-text": "var(--house-ink)",
          "--success-border": "var(--house-line)",
          "--info-bg": "var(--house-panel)",
          "--info-text": "var(--house-ink)",
          "--info-border": "var(--house-line)",
          "--warning-bg": "var(--house-panel)",
          "--warning-text": "var(--house-ink)",
          "--warning-border": "var(--house-line)",
          "--error-bg": "var(--house-panel)",
          "--error-text": "var(--house-accent-ink)",
          "--error-border": "var(--house-accent-ink)",
          "--border-radius": "0",
        } as React.CSSProperties
      }
      toastOptions={{
        unstyled: true,
        // Sonner's stylesheet draws a shadow round a focused toast; a style
        // takes it away (no class may carry a focus style).
        style: { boxShadow: "none" },
        classNames: {
          toast: cn(
            "flex w-(--width) items-center gap-2 border border-solid border-line bg-popover p-4 text-sm text-popover-foreground",
            "ease-out! *:ease-out! [animation-timing-function:var(--house-ease)]!",
            "data-[mounted=false]:[--y:none]! data-[removed=true]:data-[front=true]:[--y:none]!",
            // Sonner's unlayered stylesheet sets [data-sonner-toast]{outline:0},
            // which beats the ring house.css draws in the base layer; this puts
            // the house ring back, important to outweigh it (allowed by name
            // in test/gate-allow.json, orchestrator ruling 2026-11-17).
            "focus-visible:outline-2! focus-visible:outline-offset-2! focus-visible:outline-solid! focus-visible:outline-ring!"
          ),
          icon: "flex size-4 shrink-0 items-center justify-center *:[animation-timing-function:var(--house-ease)]!",
          loader: "ease-out!",
          content: "flex min-w-0 flex-1 flex-col gap-0.5",
          title: "font-medium",
          description: "text-muted-foreground!",
          actionButton: cn(buttonVariants({ variant: "default", size: "sm" })),
          cancelButton: cn(buttonVariants({ variant: "outline", size: "sm" })),
          closeButton: cn(
            buttonVariants({ variant: "outline", size: "icon-xs" }),
            "absolute top-0 left-0 z-10 -translate-x-1/3 -translate-y-1/3 border-line! bg-popover! text-popover-foreground! hover:bg-accent!"
          ),
        },
      }}
      {...props}
    />
  )
}

export { Toaster }
