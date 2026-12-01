import { cn } from "@/lib/utils"

/** shadcn's Skeleton (radix-lyra), as the house has it already: a flat, square block on the sunk face that pulses on the house ease. */
function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="skeleton"
      className={cn("animate-pulse bg-muted", className)}
      {...props}
    />
  )
}

export { Skeleton }
