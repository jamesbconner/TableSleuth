import { useSearchParams } from 'react-router'
import type { TableBelow } from '@/api/types'
import { AddAll, SelectedTable, TableRow } from '@/components/AddTables'
import { TextLink } from '@/components/ui/TextLink'
import { useTablesBelow } from '@/hooks/useConnections'
import { useAddTables } from '@/hooks/useLibrary'
import { belowLink } from '@/utils/belowLink'

const NOTE = 'px-4 py-3 text-sm text-gray-600 dark:text-gray-400'

function described({ name, path, library_id: libraryId }: TableBelow) {
  return { source: { kind: 'path' as const, path }, name: name || path, libraryId }
}

function summary(count: number, complete: boolean): string {
  if (count === 0) return complete ? 'No tables' : 'No tables so far'
  const counted = `${count.toLocaleString('en-US')} table${count === 1 ? '' : 's'}`
  return complete ? counted : `The first ${counted}`
}

function List({ path }: { path: string }) {
  const { data, error } = useTablesBelow(path)
  const adding = useAddTables()
  if (error) {
    return (
      <p
        role="alert"
        className="px-4 py-3 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]"
      >
        {error.message}.
      </p>
    )
  }
  if (!data) {
    return (
      <p role="status" className={NOTE}>
        Looking for tables in {path}…
      </p>
    )
  }
  const tables = data.tables.map((table) => ({ ...described(table), format: table.format }))
  return (
    <>
      <div className={NOTE}>
        <p role="status" className="break-words">
          {summary(tables.length, data.complete)} in {path} and the folders in it.
        </p>
        {!data.complete && (
          <p>This folder is too large to look at all of it. Enter a folder further down.</p>
        )}
      </div>
      <AddAll tables={tables} adding={adding} />
      {tables.length > 0 && (
        <ul className="max-h-96 divide-y overflow-y-auto" aria-label="Tables found">
          {tables.map((table) => (
            <TableRow
              key={table.source.path}
              {...table}
              to={belowLink(path, table.source.path)}
              busy={adding.progress !== null}
            />
          ))}
        </ul>
      )}
    </>
  )
}

function Selected({ under, path }: { under: string; path: string }) {
  // Known already, except when this address is opened directly.
  const { data } = useTablesBelow(under)
  const found = data?.tables.find((table) => table.path === path)
  return (
    <div className="mt-3">
      <p className="text-sm">
        <TextLink to={belowLink(under)}>All tables found in {under}</TextLink>
      </p>
      <SelectedTable
        source={{ kind: 'path', path }}
        name={found?.name || path}
        libraryId={found?.library_id}
      />
    </div>
  )
}

/** The tables in a folder and in all folders in it, or one of them. Both are in the address. */
export function TablesBelow() {
  const [params] = useSearchParams()
  const under = params.get('under')
  const path = params.get('path')
  if (!under) return null
  if (path) return <Selected under={under} path={path} />
  return (
    <section aria-label="Tables found" className="card mt-3 divide-y">
      <List key={under} path={under} />
    </section>
  )
}
