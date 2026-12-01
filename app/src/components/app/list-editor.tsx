import { useId, useState } from 'react'
import { PlusIcon, XIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

/**
 * A list of short entries (folders, sites, words) that is easy to add to and take from: each
 * entry on its own line with a remove button, and a field with an add button under them. Enter
 * adds too. Entries are shown in mono, as typed.
 */
export function ListEditor({
  value,
  onChange,
  placeholder,
  empty = 'Nothing here yet.',
  invalid,
  label,
  describedBy,
}: {
  value: string[]
  onChange: (next: string[]) => void
  placeholder?: string
  empty?: string
  invalid?: boolean
  /** What the list is, for screen readers ("Never send these sites"). */
  label: string
  describedBy?: string
}) {
  const [entry, setEntry] = useState('')
  const inputId = useId()
  const trimmed = entry.trim()
  const duplicate = trimmed !== '' && value.includes(trimmed)

  function add() {
    if (!trimmed || duplicate) return
    onChange([...value, trimmed])
    setEntry('')
  }

  return (
    <div className="flex flex-col gap-2">
      {value.length > 0 ? (
        <ul aria-label={label} className={cn('flex flex-col border border-solid border-border', invalid && 'border-destructive')}>
          {value.map((item, i) => (
            <li
              key={`${item}-${i}`}
              className="flex min-h-9 items-center justify-between gap-2 border-t border-solid border-rule py-1 pr-1 pl-3 first:border-t-0"
            >
              <span className="min-w-0 font-mono text-small break-all text-foreground">{item}</span>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={`Remove ${item}`}
                onClick={() => onChange(value.filter((_, j) => j !== i))}
              >
                <XIcon />
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="border border-dashed border-border px-3 py-2 text-small text-muted-foreground">{empty}</p>
      )}
      <div className="flex gap-2">
        <label htmlFor={inputId} className="sr-only">
          Add to {label}
        </label>
        <Input
          id={inputId}
          value={entry}
          placeholder={placeholder}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          onChange={(e) => setEntry(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              add()
            }
          }}
        />
        <Button type="button" variant="outline" onClick={add} disabled={!trimmed || duplicate}>
          <PlusIcon data-icon="inline-start" />
          add
        </Button>
      </div>
      {duplicate && <p className="text-small text-muted-foreground">That’s already on the list.</p>}
    </div>
  )
}
