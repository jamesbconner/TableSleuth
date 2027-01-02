import { useId, useState } from 'react'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { formatCount } from '@/utils/format'

/** More at once would be slow to draw. */
const SHOWN = 200

interface Props {
  names: string[]
  /** Null for all of them. */
  chosen: string[] | null
  onChoose: (chosen: string[] | null) => void
  /** For the button, when this isn't about which columns to read. */
  label?: string
}

/** Chooses some of a table's columns. */
export function ColumnChoice({ names, chosen, onChoose, label }: Props) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const panel = useId()
  const ticked = new Set(chosen ?? names)
  const all = `${formatCount(names.length)} columns`
  const wanted = text.trim().toLowerCase()
  const found = names.filter((name) => name.toLowerCase().includes(wanted))

  function toggle(name: string) {
    const after = names.filter((each) => ticked.has(each) !== (each === name))
    onChoose(after.length === names.length ? null : after)
  }

  return (
    <>
      <Button
        variant="quiet"
        className="inline-flex items-center gap-1 border py-2"
        aria-expanded={open}
        aria-controls={open ? panel : undefined}
        onClick={() => setOpen(!open)}
      >
        {label ?? (chosen ? `${formatCount(chosen.length)} of ${all}` : 'All columns')}
        <svg
          aria-hidden
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          className={`size-4 ${open ? '-rotate-90' : 'rotate-90'}`}
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
        </svg>
      </Button>
      {open && (
        <fieldset id={panel} className="card min-w-0 basis-full px-4 py-3">
          <legend className="sr-only">{label ?? 'Columns to read'}</legend>
          <div className="flex flex-wrap items-center gap-2">
            {names.length > 10 && (
              <Input
                type="search"
                aria-label="Find a column"
                placeholder="Find a column"
                className="w-full sm:w-64"
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
            )}
            {label === undefined && (
              <Button variant="quiet" disabled={!chosen} onClick={() => onChoose(null)}>
                All
              </Button>
            )}
            <Button variant="quiet" disabled={!ticked.size} onClick={() => onChoose([])}>
              None
            </Button>
          </div>
          <div className="mt-2 grid max-h-60 gap-x-6 overflow-y-auto sm:grid-cols-2 lg:grid-cols-3">
            {found.slice(0, SHOWN).map((name) => (
              <label key={name} className="flex min-w-0 items-center gap-2 py-1 text-sm">
                <input type="checkbox" checked={ticked.has(name)} onChange={() => toggle(name)} />
                <span className="min-w-0 truncate font-mono text-xs" title={name}>
                  {name}
                </span>
              </label>
            ))}
          </div>
          {found.length > SHOWN && (
            <p className="mt-2 text-xs text-gray-600 dark:text-gray-400">
              The first {SHOWN} of {formatCount(found.length)}. Search to find others.
            </p>
          )}
        </fieldset>
      )}
    </>
  )
}
