import { useState } from 'react'
import { Button } from '@/components/ui/Button'
import { saveCsv } from '@/utils/csv'

interface Props {
  /** The name of the file, without its ending. */
  name: string
  /** Makes the text. It can take a while, when there is more than the page has loaded. */
  text: () => string | Promise<string>
  className?: string
}

/** Saves what the page shows as a CSV file. */
export function SaveCsv({ name, text, className }: Props) {
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function save() {
    setSaving(true)
    setError(null)
    try {
      saveCsv(name, await text())
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unknown error')
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <Button variant="quiet" className={className} disabled={saving} onClick={() => void save()}>
        {saving ? 'Saving…' : 'Save as CSV'}
      </Button>
      {error && (
        <p
          role="alert"
          className="text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]"
        >
          The file could not be saved: {error}.
        </p>
      )}
    </>
  )
}
