import { useState } from 'react'
import { EyeIcon } from 'lucide-react'
import { useCompanion } from '@/app/companion'
import { Section } from '@/components/app/page'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Spinner } from '@/components/ui/spinner'
import type { Preview } from '@/lib/api'
import { clockTime } from '@/lib/sources'

const number = new Intl.NumberFormat()

/** "Preview what would be sent": counted on this computer from the saved settings; nothing is sent. */
export function PreviewPanel({ source, dirty }: { source: 'notes' | 'history'; dirty: boolean }) {
  const { api } = useCompanion()
  const [preview, setPreview] = useState<Preview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function load() {
    if (!api) return
    setLoading(true)
    setError(null)
    try {
      setPreview(await api.preview(source))
    } catch (e) {
      setPreview(null)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  return (
    <Section
      icon={<EyeIcon />}
      title="Preview what would be sent"
      description="Counted here on this computer from your saved settings. Nothing is sent while you look."
      actions={
        <Button variant="outline" onClick={load} disabled={loading}>
          {loading && <Spinner data-icon="inline-start" />}
          {preview || error ? 'look again' : 'show preview'}
        </Button>
      }
    >
      {dirty && (preview || error) && (
        <p className="text-small text-muted-foreground">You have unsaved changes; save them to see their effect here.</p>
      )}
      {error && (
        <p role="alert" className="text-small text-destructive">
          {error}
        </p>
      )}
      {preview && (
        <Card size="sm">
          <CardContent className="flex flex-col gap-5">
            <div className="flex flex-wrap gap-x-10 gap-y-3">
              <Stat value={preview.count} label={preview.source === 'notes' ? 'notes would be sent' : 'visits would be sent'} />
              <Stat
                value={preview.source === 'notes' ? preview.excluded : preview.dropped}
                label={preview.source === 'notes' ? 'left out by your list' : 'left out (your list and private addresses)'}
              />
              {preview.source === 'history' && (
                <div className="flex flex-col gap-1">
                  <span className="label">browsers found</span>
                  <span className="text-small text-foreground">
                    {preview.browsers.length ? preview.browsers.map(browserName).join(', ') : 'None on this computer'}
                  </span>
                </div>
              )}
            </div>

            {preview.sample.length > 0 && (
              <div className="flex flex-col gap-2">
                <span className="label">{preview.source === 'notes' ? 'the first few, by name' : 'the most recent'}</span>
                <ul className="flex flex-col border border-solid border-rule">
                  {preview.source === 'notes'
                    ? preview.sample.map((path) => (
                        <li key={path} className="border-t border-solid border-rule px-3 py-1.5 font-mono text-small break-all text-foreground first:border-t-0">
                          {path}
                        </li>
                      ))
                    : preview.sample.map((visit, i) => (
                        <li key={`${visit.at}-${i}`} className="flex flex-col gap-0.5 border-t border-solid border-rule px-3 py-2 first:border-t-0">
                          <span className="text-small text-foreground">{visit.title || 'Untitled page'}</span>
                          <span className="flex flex-wrap gap-x-3 font-mono text-label break-all text-muted-foreground">
                            <span>{visit.url}</span>
                            <span>{clockTime(visit.at)}</span>
                          </span>
                        </li>
                      ))}
                </ul>
              </div>
            )}
            {preview.count === 0 && (
              <p className="text-small text-muted-foreground">
                {preview.source === 'notes'
                  ? 'No notes would be sent. Check the folder holds markdown or text files, and that your list doesn’t leave everything out.'
                  : 'No visits would be sent. Check the browsers you picked are the ones you use on this computer.'}
              </p>
            )}
          </CardContent>
        </Card>
      )}
    </Section>
  )
}

function Stat({ value, label }: { value: number; label: string }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-h2 leading-none font-medium tracking-head">{number.format(value)}</span>
      <span className="label">{label}</span>
    </div>
  )
}

/** "firefox:abc.default" -> "Firefox (abc.default)". */
function browserName(entry: string): string {
  const [kind, ...rest] = entry.split(':')
  const name = { chrome: 'Chrome', chromium: 'Chromium', brave: 'Brave', edge: 'Edge', firefox: 'Firefox' }[kind] ?? kind
  return rest.length ? `${name} (${rest.join(':')})` : name
}
