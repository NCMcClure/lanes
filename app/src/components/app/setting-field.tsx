/**
 * One setting, drawn from the field the API describes: its label, help and type decide the
 * control. Values are whatever the API stores (strings, numbers, booleans, lists of strings).
 */
import { useId } from 'react'
import { FolderOpenIcon } from 'lucide-react'
import { ListEditor } from '@/components/app/list-editor'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Field, FieldContent, FieldDescription, FieldError, FieldLabel, FieldSet, FieldLegend } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { MASK, type FieldSpec } from '@/lib/api'
import { inTauri, pickFolder } from '@/lib/shell'

const PLACEHOLDERS: Partial<Record<FieldSpec['type'], string>> = {
  url: 'http://192.168.1.10:5055',
  folder: inTauri ? 'No folder chosen' : 'The folder’s full location',
  note: 'README.md',
}

const BROWSER_NAMES: Record<string, string> = {
  chrome: 'Chrome',
  chromium: 'Chromium',
  brave: 'Brave',
  edge: 'Edge',
  firefox: 'Firefox',
}

function choiceName(choice: string): string {
  return BROWSER_NAMES[choice] ?? choice
}

export function SettingField({
  spec,
  value,
  saved,
  onChange,
  error,
}: {
  spec: FieldSpec
  /** What the control shows: the draft if changed, else the saved value, else the default. */
  value: unknown
  /** The saved value as the API sent it (a secret is MASK when set). */
  saved: unknown
  onChange: (next: unknown) => void
  error?: string
}) {
  const id = useId()
  const helpId = `${id}-help`
  const errorId = `${id}-error`
  const describedBy = [spec.help && helpId, error && errorId].filter(Boolean).join(' ') || undefined
  const invalid = Boolean(error)
  const label = spec.label

  const help = spec.help ? <FieldDescription id={helpId}>{spec.help}</FieldDescription> : null
  const problem = error ? <FieldError id={errorId}>{error}</FieldError> : null

  // On or off, with the label beside the switch. A choice with a single option reads the same way.
  if (spec.type === 'bool' || (spec.type === 'choice' && spec.choices?.length === 1 && !spec.required)) {
    const only = spec.choices?.[0]
    const checked = spec.type === 'bool' ? value === true : value === only
    return (
      <Field orientation="horizontal" data-invalid={invalid || undefined} data-field={spec.key}>
        <FieldContent>
          <Label htmlFor={id} className="font-sans text-small leading-snug font-normal tracking-normal text-foreground normal-case">
            {label}
          </Label>
          {help}
          {problem}
        </FieldContent>
        <Switch
          id={id}
          checked={checked}
          aria-describedby={describedBy}
          aria-invalid={invalid || undefined}
          onCheckedChange={(on) => onChange(spec.type === 'bool' ? on : on ? only : null)}
        />
      </Field>
    )
  }

  // A list with fixed options: one checkbox per option.
  if (spec.type === 'list' && spec.choices) {
    const chosen = Array.isArray(value) ? (value as string[]) : []
    return (
      <FieldSet data-field={spec.key} data-invalid={invalid || undefined}>
        <FieldLegend variant="label">{label}</FieldLegend>
        {help}
        <div className="flex flex-wrap gap-x-6 gap-y-3">
          {spec.choices.map((choice) => (
            <div key={choice} className="flex items-center gap-2">
              <Checkbox
                id={`${id}-${choice}`}
                checked={chosen.includes(choice)}
                onCheckedChange={(on) =>
                  onChange(on === true ? spec.choices!.filter((c) => c === choice || chosen.includes(c)) : chosen.filter((c) => c !== choice))
                }
              />
              <Label htmlFor={`${id}-${choice}`} className="font-sans text-small font-normal tracking-normal text-foreground normal-case">
                {choiceName(choice)}
              </Label>
            </div>
          ))}
        </div>
        {problem}
      </FieldSet>
    )
  }

  if (spec.type === 'list') {
    return (
      <Field data-invalid={invalid || undefined} data-field={spec.key}>
        <FieldLabel asChild>
          <span>{label}</span>
        </FieldLabel>
        {help}
        <ListEditor
          label={spec.label}
          value={Array.isArray(value) ? (value as string[]) : []}
          onChange={onChange}
          invalid={invalid}
          describedBy={describedBy}
          placeholder={spec.key.startsWith('exclude_sites') ? 'mybank.com' : spec.key === 'exclude' ? 'Private/**' : undefined}
          empty={spec.key.startsWith('exclude') ? 'Nothing is left out yet.' : 'Nothing here yet.'}
        />
        {problem}
      </Field>
    )
  }

  if (spec.type === 'choice') {
    return (
      <Field data-invalid={invalid || undefined} data-field={spec.key}>
        <FieldLabel htmlFor={id}>{label}</FieldLabel>
        <div>
          <Select value={typeof value === 'string' ? value : undefined} onValueChange={(v) => onChange(v)}>
            <SelectTrigger id={id} className="w-56" aria-invalid={invalid || undefined} aria-describedby={describedBy}>
              <SelectValue placeholder="Choose one" />
            </SelectTrigger>
            <SelectContent>
              {spec.choices?.map((choice) => (
                <SelectItem key={choice} value={choice}>
                  {choiceName(choice)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        {help}
        {problem}
      </Field>
    )
  }

  if (spec.type === 'folder' && inTauri) {
    const folder = typeof value === 'string' ? value : ''
    return (
      <Field data-invalid={invalid || undefined} data-field={spec.key}>
        <FieldLabel htmlFor={id}>{label}</FieldLabel>
        <div className="flex gap-2">
          <Input
            id={id}
            readOnly
            value={folder}
            placeholder={PLACEHOLDERS.folder}
            className="font-mono"
            aria-invalid={invalid || undefined}
            aria-describedby={describedBy}
            onClick={async () => {
              const chosen = await pickFolder(spec.label)
              if (chosen) onChange(chosen)
            }}
          />
          <Button
            type="button"
            variant="outline"
            onClick={async () => {
              const chosen = await pickFolder(spec.label)
              if (chosen) onChange(chosen)
            }}
          >
            <FolderOpenIcon data-icon="inline-start" />
            choose
          </Button>
          {folder && !spec.required && (
            <Button type="button" variant="ghost" onClick={() => onChange('')}>
              clear
            </Button>
          )}
        </div>
        {help}
        {problem}
      </Field>
    )
  }

  if (spec.type === 'int') {
    return (
      <Field data-invalid={invalid || undefined} data-field={spec.key}>
        <FieldLabel htmlFor={id}>{label}</FieldLabel>
        <div>
          <Input
            id={id}
            type="number"
            inputMode="numeric"
            className="w-40"
            min={spec.min}
            max={spec.max}
            step={1}
            value={typeof value === 'number' ? value : ''}
            placeholder={spec.default !== undefined ? String(spec.default) : undefined}
            aria-invalid={invalid || undefined}
            aria-describedby={describedBy}
            onChange={(e) => onChange(e.target.value === '' ? null : Number(e.target.value))}
          />
        </div>
        {help}
        {problem}
      </Field>
    )
  }

  // text, secret, url, note, and folder outside the app
  const secret = spec.type === 'secret'
  const savedSecret = secret && saved === MASK
  return (
    <Field data-invalid={invalid || undefined} data-field={spec.key}>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <Input
        id={id}
        type={secret ? 'password' : spec.type === 'url' ? 'url' : 'text'}
        autoComplete={secret ? 'new-password' : 'off'}
        spellCheck={false}
        className={spec.type === 'folder' || spec.type === 'note' ? 'font-mono' : undefined}
        value={typeof value === 'string' && value !== MASK ? value : ''}
        placeholder={
          savedSecret
            ? 'Saved. Type a new one to replace it.'
            : typeof spec.default === 'string'
              ? spec.default
              : PLACEHOLDERS[spec.type]
        }
        aria-invalid={invalid || undefined}
        aria-describedby={describedBy}
        onChange={(e) => onChange(secret && e.target.value === '' && savedSecret ? MASK : e.target.value)}
      />
      {help}
      {problem}
    </Field>
  )
}
