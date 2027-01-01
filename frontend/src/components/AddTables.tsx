import type { ReactNode } from 'react'
import type { LibraryTable, TableFormat, TableSource } from '@/api/types'
import { TablePreview } from '@/components/TablePreview'
import { Button } from '@/components/ui/Button'
import { TextLink } from '@/components/ui/TextLink'
import { useAddTable, useAddTables, useTables } from '@/hooks/useLibrary'
import { FORMATS } from '@/utils/formats'
import { sourceAddress } from '@/utils/source'

const ERROR = 'mt-1 text-xs text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'

function findIn(library: LibraryTable[] | undefined, source: TableSource, id?: number | null) {
  return library?.find(
    (table) => table.id === id || sourceAddress(table.source) === sourceAddress(source),
  )
}

interface Addable {
  source: TableSource
  /** The table in the library that is known to be the same one, whatever its source. */
  libraryId?: number | null
}

interface AddAllProps {
  tables: Addable[]
  adding: ReturnType<typeof useAddTables>
}

/** Adds every table in the list that is not in the library yet. */
export function AddAll({ tables, adding }: AddAllProps) {
  const { data: library } = useTables()
  const { progress, failures, start, stop } = adding
  const missing = library
    ? tables.filter(({ source, libraryId }) => !findIn(library, source, libraryId))
    : []
  if (!progress && missing.length < 2 && failures.length === 0) return null

  return (
    <div className="px-4 py-2 text-sm">
      <div className="flex items-center justify-between gap-4">
        <p role="status" className="text-gray-600 dark:text-gray-400">
          {progress && `Checking table ${progress.current} of ${progress.total}…`}
        </p>
        {(progress || missing.length > 1) && (
          <Button
            variant="quiet"
            onClick={progress ? stop : () => void start(missing.map(({ source }) => source))}
          >
            {progress ? 'Stop' : `Add all ${missing.length}`}
          </Button>
        )}
      </div>
      {failures.length > 0 && (
        <div role="alert" className={`max-h-40 overflow-y-auto ${ERROR}`}>
          <ul className="space-y-1">
            {failures.map(({ item: source, message }) => (
              <li key={sourceAddress(source)}>
                {source.kind === 'catalog' ? source.table : source.path} could not be added:{' '}
                {message}.
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

interface AddOneProps extends Addable {
  name: string
  busy?: boolean
  variant?: 'primary' | 'quiet'
  children: ReactNode
}

/** Adds a table, or leads to it when the library has it. */
function AddOne({
  source,
  libraryId,
  name,
  busy = false,
  variant = 'quiet',
  children,
}: AddOneProps) {
  const { data: library } = useTables()
  const add = useAddTable()
  const added = findIn(library, source, libraryId)

  return (
    <>
      <div className="flex items-center justify-between gap-4">
        {children}
        {added ? (
          <TextLink
            to={`/tables/${added.id}`}
            className="px-2 py-1 text-xs font-medium whitespace-nowrap"
          >
            In the library
          </TextLink>
        ) : (
          <Button
            variant={variant}
            aria-label={`Add ${name}`}
            disabled={add.isPending || busy}
            onClick={() => add.mutate(source)}
          >
            {add.isPending ? 'Checking…' : 'Add'}
          </Button>
        )}
      </div>
      {add.error && (
        <p role="alert" className={ERROR}>
          {add.error.message}.
        </p>
      )}
    </>
  )
}

interface TableRowProps extends Addable {
  name: string
  format: TableFormat
  /** The page with its details. */
  to: string
  busy: boolean
}

export function TableRow({ name, format, to, busy, ...table }: TableRowProps) {
  return (
    <li className="px-4 py-2 text-sm">
      <AddOne {...table} name={name} busy={busy}>
        <div className="min-w-0 break-words">
          {busy ? (
            // Leaving the list would stop adding its tables.
            <span className="text-gray-900 dark:text-gray-100">{name}</span>
          ) : (
            <TextLink to={to}>{name}</TextLink>
          )}{' '}
          <span className="ml-1 text-gray-500 dark:text-gray-400">{FORMATS[format]}</span>
        </div>
      </AddOne>
    </li>
  )
}

/** One table of a list, before it is added. */
export function SelectedTable({ name, ...table }: Addable & { name: string }) {
  return (
    <section aria-labelledby="selected" className="mt-4">
      <AddOne {...table} name={name} variant="primary">
        <h3
          id="selected"
          className="min-w-0 font-medium break-words text-gray-900 dark:text-gray-100"
        >
          {name}
        </h3>
      </AddOne>
      <TablePreview source={table.source} />
    </section>
  )
}
