import { useSearchParams } from 'react-router'
import type { LibraryTable } from '@/api/types'
import { ResultBadge } from '@/components/ResultBadge'
import { Input } from '@/components/ui/Input'
import { TextLink } from '@/components/ui/TextLink'
import { ButtonLink } from '@/components/ui/Button'
import { useTables } from '@/hooks/useLibrary'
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

function Row({ table }: { table: LibraryTable }) {
  const { report, source } = table
  return (
    <tr>
      <th scope="row" className="px-4 py-3 text-left font-medium">
        <TextLink to={`/tables/${table.id}`} className="break-words">
          {table.name}
        </TextLink>
      </th>
      <td className="px-4 py-3 whitespace-nowrap">{FORMATS[report.format]}</td>
      <td className="hidden px-4 py-3 md:table-cell" title={sourceAddress(source)}>
        {sourceLabel(source)}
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
          <Input
            type="search"
            aria-label="Filter tables"
            placeholder="Filter by name, source or format"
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
                  <th className="px-4 py-2 text-left font-medium">Format</th>
                  <th className="hidden px-4 py-2 text-left font-medium md:table-cell">Source</th>
                  <th className="hidden px-4 py-2 text-right font-medium sm:table-cell">Rows</th>
                  <th className="hidden px-4 py-2 text-right font-medium md:table-cell">Files</th>
                  <th className="hidden px-4 py-2 text-right font-medium sm:table-cell">Size</th>
                  <th className="px-4 py-2 text-left font-medium">State</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {shown.map((table) => (
                  <Row key={table.id} table={table} />
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </>
  )
}
