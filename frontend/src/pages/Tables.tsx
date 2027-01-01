import { useSearchParams } from 'react-router'
import type { LibraryTable, TableSource } from '@/api/types'
import { ResultBadge } from '@/components/ResultBadge'
import { Input } from '@/components/ui/Input'
import { TextLink } from '@/components/ui/TextLink'
import { ButtonLink } from '@/components/ui/Button'
import { Notice } from '@/components/ui/Notice'
import { useCatalogs } from '@/hooks/useConnections'
import { useTables } from '@/hooks/useLibrary'
import { useLostCatalogs } from '@/hooks/useLostCatalogs'
import { CATALOG_KINDS } from '@/utils/catalogKinds'
import { formatBytes, formatCount } from '@/utils/format'
import { sourceAddress, sourceLabel } from '@/utils/source'
import { PageHeading } from '@/components/ui/PageHeading'

const FORMATS = { iceberg: 'Iceberg', delta: 'Delta' }
const NUMBER = 'px-4 py-3 text-right tabular-nums whitespace-nowrap'

function matches({ name, source, report }: LibraryTable, filter: string): boolean {
  return `${name} ${sourceAddress(source)} ${report.format}`
    .toLowerCase()
    .includes(filter.trim().toLowerCase())
}

/** The catalog and its kind, or what the table is opened from instead. */
function Catalog({ source, isLost }: { source: TableSource; isLost: boolean }) {
  const { data: catalogs } = useCatalogs()
  if (source.kind === 'path') return <>{sourceLabel(source)}</>
  const kind = catalogs?.find(({ name }) => name === source.catalog)?.kind
  return (
    <>
      <span className="break-words">{source.catalog}</span>
      {isLost && (
        <span className="block text-xs text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]">
          No longer configured
        </span>
      )}
      {kind && (
        <span className="block text-xs text-gray-600 dark:text-gray-400">
          {CATALOG_KINDS[kind]}
        </span>
      )}
    </>
  )
}

function LostCatalogs({ tables, catalogs }: ReturnType<typeof useLostCatalogs>) {
  if (tables.length === 0) return null
  const one = tables.length === 1
  return (
    <Notice>
      {one ? '1 table names a catalog' : `${formatCount(tables.length)} tables name catalogs`} that
      your configuration no longer has: {catalogs.join(', ')}. {one ? 'It' : 'They'} can’t be read
      again until .pyiceberg.yaml uses {catalogs.length === 1 ? 'this name' : 'these names'}. What
      earlier inspections found is still here, and would be lost if you remove{' '}
      {one ? 'the table' : 'the tables'}.
    </Notice>
  )
}

function Row({ table, isLost }: { table: LibraryTable; isLost: boolean }) {
  const { report, source } = table
  return (
    <tr>
      <th scope="row" className="px-4 py-3 text-left font-medium">
        <TextLink to={`/tables/${table.id}`} className="break-words">
          {table.name}
        </TextLink>
      </th>
      <td className="hidden px-4 py-3 whitespace-nowrap sm:table-cell">{FORMATS[report.format]}</td>
      <td className="px-4 py-3" title={sourceAddress(source)}>
        <Catalog source={source} isLost={isLost} />
      </td>
      <td className={`${NUMBER} hidden sm:table-cell`}>{formatCount(report.rows)}</td>
      <td className={`${NUMBER} hidden md:table-cell`}>{formatCount(report.files)}</td>
      <td className={`${NUMBER} hidden sm:table-cell`}>{formatBytes(report.bytes)}</td>
      <td className="px-4 py-3">
        <ResultBadge table={table} />
      </td>
    </tr>
  )
}

export default function Tables() {
  const { data: tables, error } = useTables()
  const [params, setParams] = useSearchParams()
  const filter = params.get('q') ?? ''
  const shown = tables?.filter((table) => matches(table, filter)) ?? []
  const lost = useLostCatalogs(tables)

  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <PageHeading title="Tables">Tables</PageHeading>
        <ButtonLink to="/tables/add">Add a table</ButtonLink>
      </div>

      <div className="mt-1 text-sm text-gray-600 dark:text-gray-400">
        {error && <p role="alert">The tables could not be loaded ({error.message}).</p>}
        {!error && !tables && <p>Loading…</p>}
        {tables?.length === 0 && (
          <p>No tables yet. Add one from a catalog, from S3 or from your local tables folder.</p>
        )}
      </div>

      {tables && tables.length > 0 && (
        <>
          <LostCatalogs {...lost} />
          <Input
            type="search"
            aria-label="Filter tables"
            placeholder="Filter by name, catalog or format"
            className="mt-4 w-full sm:w-80"
            value={filter}
            onChange={(event) =>
              setParams(event.target.value ? { q: event.target.value } : {}, { replace: true })
            }
          />
          {shown.length === 0 ? (
            <p className="mt-4 text-sm text-gray-600 dark:text-gray-400">
              No table matches this filter.
            </p>
          ) : (
            <table className="card mt-4 w-full text-sm text-gray-700 dark:text-gray-300">
              <thead className="border-b text-xs text-gray-600 dark:text-gray-400">
                <tr>
                  <th className="px-4 py-2 text-left font-medium">Name</th>
                  <th className="hidden px-4 py-2 text-left font-medium sm:table-cell">Format</th>
                  <th className="px-4 py-2 text-left font-medium">Catalog</th>
                  <th className="hidden px-4 py-2 text-right font-medium sm:table-cell">Rows</th>
                  <th className="hidden px-4 py-2 text-right font-medium md:table-cell">Files</th>
                  <th className="hidden px-4 py-2 text-right font-medium sm:table-cell">Size</th>
                  <th className="px-4 py-2 text-left font-medium">State</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {shown.map((table) => (
                  <Row key={table.id} table={table} isLost={lost.tables.includes(table)} />
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </>
  )
}
