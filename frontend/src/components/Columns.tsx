import { useState } from 'react'
import type { ColumnSearches, TableColumn } from '@/api/types'
import { Input } from '@/components/ui/Input'
import { SortHead } from '@/components/ui/SortHead'
import { orderColumns, type ColumnOrder, type ColumnSearch } from '@/utils/columns'
import { formatBytes, formatCount, formatPart } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const SMALL = 'block text-xs text-gray-600 dark:text-gray-400'
const MONO = 'font-mono text-xs break-all text-gray-900 dark:text-gray-100'

/** An average, which only has a fraction when that says something. */
function average(files: number): string {
  return files >= 100 ? formatCount(Math.round(files)) : `${Number(files.toFixed(1))}`
}

/** How many files a search for one value of a column opens. */
function FilesToOpen({ search, files }: { search: ColumnSearch | undefined; files: number }) {
  // A column made of others has no values of its own.
  if (!search) return null
  const { files: opened, part, without_limits: withoutLimits } = search
  if (opened === null) return <span className={SMALL}>Unknown</span>
  if (opened === 0) return <span className={SMALL}>None, it only has nulls</span>
  return (
    <>
      <span className="text-gray-900 dark:text-gray-100">{average(opened)}</span> of{' '}
      {formatCount(files)}
      {part !== null && <span className={SMALL}>{formatPart(part, 1)} of the data</span>}
      {!!withoutLimits && (
        <span className={SMALL}>{formatCount(withoutLimits)} without limits</span>
      )}
    </>
  )
}

interface RowProps {
  column: TableColumn
  search: ColumnSearch | undefined
  /** How many data files there are. Empty when nothing is known about searches. */
  files: number | undefined
  withIds: boolean
  withSizes: boolean
}

function Row({ column, search, files, withIds, withSizes }: RowProps) {
  return (
    <tr>
      <th scope="row" className="px-4 py-2.5 text-left align-top font-normal">
        <span className={MONO}>{column.path}</span>
        {column.comment && <span className={`break-words ${SMALL}`}>{column.comment}</span>}
      </th>
      <td className="px-4 py-2.5 align-top">
        <span className="font-mono text-xs break-words">{column.type}</span>
        {column.required && <span className={SMALL}>required</span>}
        {column.default !== null && (
          <span className={`break-words ${SMALL}`}>default {column.default || 'empty text'}</span>
        )}
      </td>
      {withIds && (
        <td className="hidden px-4 py-2.5 text-right align-top tabular-nums sm:table-cell">
          {column.id}
        </td>
      )}
      {files !== undefined && (
        <td className="px-4 py-2.5 text-right align-top tabular-nums">
          <FilesToOpen search={search} files={files} />
        </td>
      )}
      {withSizes && (
        <td className="hidden px-4 py-2.5 text-right align-top whitespace-nowrap tabular-nums sm:table-cell">
          {typeof search?.bytes === 'number' ? formatBytes(search.bytes) : ''}
        </td>
      )}
    </tr>
  )
}

/** What the number of files to open means. */
function About({ leftOut }: { leftOut: number }) {
  return (
    <p className={`mt-1 max-w-3xl ${NOTE}`}>
      Files to open is how many data files a search for one value has to open, on average. The
      fewer, the faster. It goes by the partitions, and by the smallest and largest values that the
      metadata has for each file. An engine that doesn’t use them all opens more. For lists, maps
      and a few other types the number is unknown.
      {leftOut > 0 &&
        ` There are too many files to look at every column, so it is unknown for ${formatCount(leftOut)} more.`}
    </p>
  )
}

interface HeadProps {
  order: ColumnOrder
  setOrder: (order: ColumnOrder) => void
  files: number | undefined
  withIds: boolean
  withSizes: boolean
}

function Head({ order, setOrder, files, withIds, withSizes }: HeadProps) {
  const sorting = (by: ColumnOrder, direction: 'ascending' | 'descending' = 'ascending') => ({
    sorted: order === by ? direction : undefined,
    onSort: () => setOrder(by),
  })
  return (
    <thead className="border-b text-left text-xs text-gray-600 dark:text-gray-400">
      <tr>
        {files === undefined ? (
          <th className="px-4 py-2 font-medium">Column</th>
        ) : (
          <SortHead {...sorting('schema')}>Column</SortHead>
        )}
        <th className="px-4 py-2 font-medium">Type</th>
        {withIds && (
          <th className="hidden px-4 py-2 text-right font-medium sm:table-cell">Field id</th>
        )}
        {files !== undefined && (
          <SortHead className="text-right" {...sorting('files')}>
            Files to open
          </SortHead>
        )}
        {withSizes && (
          <SortHead className="hidden text-right sm:table-cell" {...sorting('size', 'descending')}>
            Size
          </SortHead>
        )}
      </tr>
    </thead>
  )
}

interface Props {
  columns: TableColumn[]
  /** What searches have to open, if that is known. */
  searches?: ColumnSearches | null
}

/** The columns of a table with their types, and a filter for them. */
export function Columns({ columns, searches }: Props) {
  const [text, setText] = useState('')
  const [order, setOrder] = useState<ColumnOrder>('schema')
  const wanted = text.trim().toLowerCase()
  const rows = orderColumns(columns, searches?.columns ?? [], order)
  const found = rows.filter(({ column }) =>
    [column.path, column.type, column.comment].some((part) => part?.toLowerCase().includes(wanted)),
  )
  // Delta only has them with column mapping, and never says the size of a column.
  const withIds = columns.some((each) => each.id !== null)
  const withSizes = !!searches?.columns.some((each) => each.bytes !== null)
  const files = searches?.files || undefined
  return (
    <>
      <Input
        type="search"
        aria-label="Filter columns"
        placeholder="Filter by name, type or comment"
        className="mt-3 w-full sm:w-80"
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <p className={`mt-3 ${NOTE}`} role="status">
        {wanted
          ? `${formatCount(found.length)} of ${formatCount(columns.length)} match`
          : `${formatCount(columns.length)} ${columns.length === 1 ? 'column' : 'columns'}, with those inside others`}
      </p>
      {files !== undefined && <About leftOut={searches?.left_out ?? 0} />}
      {found.length > 0 && (
        <table className="card mt-3 w-full text-sm text-gray-700 dark:text-gray-300">
          <Head {...{ order, setOrder, files, withIds, withSizes }} />
          <tbody className="divide-y">
            {found.map(({ column, search }) => (
              <Row key={column.path} {...{ column, search, files, withIds, withSizes }} />
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
