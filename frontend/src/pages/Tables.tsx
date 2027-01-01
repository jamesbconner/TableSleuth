import { useSearchParams } from 'react-router'
import type { LibraryTable, TableSource } from '@/api/types'
import { LostCatalogs } from '@/components/LostCatalogs'
import { ResultBadge } from '@/components/ResultBadge'
import { Input } from '@/components/ui/Input'
import { SortHead } from '@/components/ui/SortHead'
import { TextLink } from '@/components/ui/TextLink'
import { ButtonLink } from '@/components/ui/Button'
import { useCatalogs } from '@/hooks/useConnections'
import { useDashboard } from '@/hooks/useDashboard'
import { useTables } from '@/hooks/useLibrary'
import { useLostCatalogs } from '@/hooks/useLostCatalogs'
import { useSorting } from '@/hooks/useSorting'
import { CATALOG_KINDS } from '@/utils/catalogKinds'
import { formatBytes, formatCount } from '@/utils/format'
import { FORMATS } from '@/utils/formats'
import { formatLevels } from '@/utils/levels'
import { levelsOf, sortTables, type SortColumn } from '@/utils/sortTables'
import { sourceAddress, sourceLabel } from '@/utils/source'
import { PageHeading } from '@/components/ui/PageHeading'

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

const COLUMNS: [column: SortColumn, label: string, className: string][] = [
  ['name', 'Name', 'text-left'],
  ['format', 'Format', 'hidden text-left sm:table-cell'],
  ['catalog', 'Catalog', 'text-left'],
  ['rows', 'Rows', 'hidden text-right sm:table-cell'],
  ['files', 'Files', 'hidden text-right md:table-cell'],
  ['bytes', 'Size', 'hidden text-right sm:table-cell'],
  ['findings', 'Open findings', 'hidden text-left md:table-cell'],
]

function OpenFindings({
  id,
  dashboard,
}: {
  id: number
  dashboard: ReturnType<typeof useDashboard>
}) {
  const { data, error } = dashboard
  if (!data) return error ? 'Unknown' : '…'
  const levels = levelsOf(id, data)
  if (!levels) return 'Not checked'
  const text = formatLevels(levels)
  return text ? <TextLink to={`/tables/${id}/findings`}>{text}</TextLink> : 'None'
}

interface RowProps {
  table: LibraryTable
  isLost: boolean
  dashboard: ReturnType<typeof useDashboard>
}

function Row({ table, isLost, dashboard }: RowProps) {
  const { report, source } = table
  return (
    <tr>
      <th scope="row" className="px-4 py-3 text-left font-medium">
        <TextLink to={`/tables/${table.id}`} className="wrap-anywhere">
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
      <td className="hidden px-4 py-3 md:table-cell">
        <OpenFindings id={table.id} dashboard={dashboard} />
      </td>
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
  const dashboard = useDashboard()
  const { sorting, sortBy } = useSorting()
  const found = tables?.filter((table) => matches(table, filter)) ?? []
  const shown = sortTables(found, sorting, dashboard.data)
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
          <LostCatalogs tables={tables} />
          <Input
            type="search"
            aria-label="Filter tables"
            placeholder="Filter by name, catalog or format"
            className="mt-4 w-full sm:w-80"
            value={filter}
            onChange={(event) =>
              setParams(
                (now) => {
                  if (event.target.value) now.set('q', event.target.value)
                  else now.delete('q')
                  return now
                },
                { replace: true },
              )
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
                  {COLUMNS.map(([column, label, className]) => (
                    <SortHead
                      key={column}
                      className={className}
                      sorted={
                        sorting.column === column
                          ? sorting.descending
                            ? 'descending'
                            : 'ascending'
                          : undefined
                      }
                      onSort={() => sortBy(column)}
                    >
                      {label}
                    </SortHead>
                  ))}
                  <th className="px-4 py-2 text-left font-medium">State</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {shown.map((table) => (
                  <Row
                    key={table.id}
                    table={table}
                    isLost={lost.tables.includes(table)}
                    dashboard={dashboard}
                  />
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </>
  )
}
