import { cn } from "@/lib/utils"

import { Loader2Icon } from "lucide-react"

/** shadcn's Spinner (radix-lyra), as the house has it already: lucide's loader in the current ink, turning at an even rate (animate-spin is linear on purpose). */
function Spinner({ className, ...props }: React.ComponentProps<"svg">) {
  return (
    <Loader2Icon data-slot="spinner" role="status" aria-label="Loading" className={cn("size-4 animate-spin", className)} {...props} />
  )
}

export { Spinner }
