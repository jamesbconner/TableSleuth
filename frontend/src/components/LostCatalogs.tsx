import { useState, type FormEvent } from 'react'
import type { LibraryTable } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Notice } from '@/components/ui/Notice'
import { Select } from '@/components/ui/Select'
import { useCatalogs } from '@/hooks/useConnections'
import { useMoveTables } from '@/hooks/useLibrary'
import { useLostCatalogs } from '@/hooks/useLostCatalogs'
import { CATALOG_KINDS } from '@/utils/catalogKinds'
import { formatCount } from '@/utils/format'

const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'

function count(tables: LibraryTable[]) {
  return tables.length === 1 ? '1 table' : `${formatCount(tables.length)} tables`
}

interface MoveProps {
  from: string
  tables: LibraryTable[]
}

/** Moves the tables of a catalog that is gone to another one. */
function MoveForm({ from, tables }: MoveProps) {
  const { data: catalogs } = useCatalogs()
  const [to, setTo] = useState('')
  const { progress, failures, start, stop } = useMoveTables()
  const usable = catalogs?.filter(({ kind }) => kind !== 'unsupported') ?? []

  function submit(event: FormEvent) {
    event.preventDefault()
    void start(tables.map((table) => ({ table, catalog: to })))
  }

  return (
    <li className="px-4 py-3 text-sm">
      <form className="flex flex-wrap items-center gap-x-3 gap-y-2" onSubmit={submit}>
        <span className="min-w-0 flex-1 basis-48 break-words text-gray-900 dark:text-gray-100">
          {from}{' '}
          <span className="text-gray-600 dark:text-gray-400">
            {progress
              ? `Checking table ${progress.current} of ${progress.total}…`
              : `(${count(tables)})`}
          </span>
        </span>
        <Select
          aria-label={`New catalog for the tables of ${from}`}
          className="max-w-full"
          value={to}
          disabled={!!progress}
          onChange={(event) => setTo(event.target.value)}
        >
          <option value="">Choose its new name…</option>
          {usable.map(({ name, kind }) => (
            <option key={name} value={name}>
              {name} ({CATALOG_KINDS[kind]})
            </option>
          ))}
        </Select>
        {progress ? (
          <Button onClick={stop}>Stop</Button>
        ) : (
          <Button type="submit" disabled={!to}>
            Move {count(tables)}
          </Button>
        )}
      </form>
      {failures.length > 0 && (
        <div role="alert" className={`max-h-40 overflow-y-auto ${ERROR}`}>
          <ul className="space-y-1">
            {failures.map(({ item, message }) => (
              <li key={item.table.id}>
                {item.table.name} was not moved: {message}.
              </li>
            ))}
          </ul>
        </div>
      )}
    </li>
  )
}

/**
 * Says which of these tables name a catalog that is no longer configured, and helps to move them.
 */
export function LostCatalogs({ tables }: { tables: LibraryTable[] }) {
  const lost = useLostCatalogs(tables)
  if (lost.tables.length === 0) return null
  const one = lost.tables.length === 1
  return (
    <section aria-label="Catalogs that are no longer configured">
      <Notice>
        {count(lost.tables)} can’t be read, because .pyiceberg.yaml no longer has{' '}
        {lost.catalogs.join(' or ')}. If the catalog only got another name, choose that here.
        Everything known about {one ? 'the table' : 'the tables'} is kept, but would be lost if you
        remove {one ? 'it' : 'them'}.
      </Notice>
      <ul className="card mt-2 divide-y">
        {lost.catalogs.map((name) => (
          <MoveForm
            key={name}
            from={name}
            tables={lost.tables.filter(
              ({ source }) => source.kind === 'catalog' && source.catalog === name,
            )}
          />
        ))}
      </ul>
    </section>
  )
}
