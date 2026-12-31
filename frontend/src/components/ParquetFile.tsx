import { useState } from 'react'
import type { ParquetColumn, ParquetFile, RowGroup } from '@/api/types'
import { Fact } from '@/components/ui/Fact'
import { Input } from '@/components/ui/Input'
import { Select } from '@/components/ui/Select'
import { formatBytes, formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'
const SMALL = 'block text-xs text-gray-600 dark:text-gray-400'
const NUMBER = 'px-4 py-2.5 text-right align-top whitespace-nowrap tabular-nums'
const TABLE = 'card mt-3 w-full text-sm text-gray-700 dark:text-gray-300'
const HEAD = 'border-b text-xs text-gray-600 dark:text-gray-400'

/** How much smaller compression made something. */
function saved(packed: number, unpacked: number): string {
  if (packed === 0 || unpacked <= packed) return 'not smaller than unpacked'
  return `${(unpacked / packed).toFixed(1)}× smaller than unpacked`
}

function Facts({ file }: { file: ParquetFile }) {
  const { row_groups: groups } = file
  const packed = groups.reduce((sum, { bytes }) => sum + bytes, 0)
  const unpacked = groups.reduce((sum, { unpacked_bytes: bytes }) => sum + bytes, 0)
  return (
    <dl className="card mt-4 divide-y">
      <Fact name="Size">
        {formatBytes(file.bytes)}
        {groups.length > 0 && <span className={SMALL}>{saved(packed, unpacked)}</span>}
      </Fact>
      <Fact name="Rows">
        {formatCount(file.rows)} in {formatCount(groups.length)}{' '}
        {groups.length === 1 ? 'row group' : 'row groups'}
        <span className={SMALL}>
          As stored. If the file is part of a table, the table can have deleted some of them.
        </span>
      </Fact>
      <Fact name="Written by">{file.written_by ?? 'Unknown'}</Fact>
      <Fact name="Parquet version">{file.format_version}</Fact>
      <Fact name="Footer">{formatBytes(file.footer_bytes)}</Fact>
    </dl>
  )
}

function RowGroups({ groups }: { groups: RowGroup[] }) {
  return (
    <section className="mt-6" aria-labelledby="row-groups">
      <h2 id="row-groups" className={HEADING}>
        {formatCount(groups.length)} {groups.length === 1 ? 'row group' : 'row groups'}
      </h2>
      <div className="card mt-3 max-h-80 overflow-y-auto">
        <table className="w-full text-sm text-gray-700 dark:text-gray-300">
          <thead className={HEAD}>
            <tr>
              <th className="px-4 py-2 text-left font-medium">Number</th>
              <th className="px-4 py-2 text-right font-medium">Rows</th>
              <th className="px-4 py-2 text-right font-medium">Size</th>
              <th className="hidden px-4 py-2 text-right font-medium sm:table-cell">Unpacked</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {groups.map((group, index) => (
              // They have no name but their place.
              <tr key={index}>
                <th scope="row" className="px-4 py-2.5 text-left font-normal tabular-nums">
                  {formatCount(index + 1)}
                  {group.sorted_by.length > 0 && (
                    <span className={`${SMALL} break-all`}>
                      sorted by {group.sorted_by.join(', ')}
                    </span>
                  )}
                </th>
                <td className={NUMBER}>{formatCount(group.rows)}</td>
                <td className={NUMBER}>{formatBytes(group.bytes)}</td>
                <td className={`${NUMBER} hidden sm:table-cell`}>
                  {formatBytes(group.unpacked_bytes)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Limits({ column }: { column: ParquetColumn }) {
  const { smallest, largest, nulls, values } = column
  if (smallest === null) {
    return (
      <span className={SMALL}>{values > 0 && nulls === values ? 'Only nulls' : 'Unknown'}</span>
    )
  }
  return (
    <span className="font-mono text-xs break-all">
      {smallest || 'empty text'}
      {largest !== smallest && (
        <>
          {' '}
          <span className="font-sans text-gray-600 dark:text-gray-400">to</span> {largest}
        </>
      )}
    </span>
  )
}

function ColumnRow({ column, total }: { column: ParquetColumn; total: number }) {
  return (
    <tr>
      <th scope="row" className="px-4 py-2.5 text-left align-top font-normal">
        <span className="font-mono text-xs break-all text-gray-900 dark:text-gray-100">
          {column.path}
        </span>
        <span className={SMALL}>
          {column.type}
          {column.type.toUpperCase() !== column.physical_type &&
            `, stored as ${column.physical_type}`}
        </span>
        <span className="mt-1 block md:hidden">
          <Limits column={column} />
        </span>
      </th>
      <td className="hidden px-4 py-2.5 align-top md:table-cell">
        <Limits column={column} />
      </td>
      <td className={`${NUMBER} hidden sm:table-cell`}>{formatCount(column.nulls)}</td>
      <td className={NUMBER}>
        {formatBytes(column.bytes)}
        <span className={SMALL}>
          {total > 0 ? `${((column.bytes / total) * 100).toFixed(1)}%` : ''}
        </span>
      </td>
      <td className="hidden px-4 py-2.5 align-top text-xs lg:table-cell">
        {column.compression.join(', ')}
        <span className={SMALL}>{column.encodings.join(', ')}</span>
      </td>
    </tr>
  )
}

interface Props {
  file: ParquetFile
  /** The number of a row group, or empty for all of them. */
  group: string
  onChooseGroup: (group: string) => void
}

function Columns({ file, group, onChooseGroup }: Props) {
  const { columns, row_groups: groups } = file
  const [text, setText] = useState('')
  const wanted = text.trim().toLowerCase()
  const shown = columns.filter(({ path, type }) => `${path} ${type}`.toLowerCase().includes(wanted))
  const total = columns.reduce((sum, { bytes }) => sum + bytes, 0)
  return (
    <section className="mt-6" aria-labelledby="columns">
      <h2 id="columns" className={HEADING}>
        Columns
      </h2>
      <div className="mt-3 flex flex-wrap gap-2">
        <Input
          type="search"
          aria-label="Filter columns"
          placeholder="Filter by name or type"
          className="w-full sm:w-80"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        {groups.length > 1 && (
          <Select
            aria-label="Row group"
            value={group}
            onChange={(event) => onChooseGroup(event.target.value)}
          >
            <option value="">All row groups</option>
            {groups.map((_, index) => (
              <option key={index} value={index}>
                Row group {index + 1}
              </option>
            ))}
          </Select>
        )}
      </div>
      <p className={`mt-3 ${NOTE}`} role="status">
        {wanted
          ? `${formatCount(shown.length)} of ${formatCount(columns.length)} match`
          : `${formatCount(columns.length)} ${columns.length === 1 ? 'column' : 'columns'}. The values are the smallest and largest that the writer noted, and long text can be shortened. They are unknown when the file doesn’t say, or not reliably.`}
      </p>
      {shown.length > 0 && (
        <table className={TABLE}>
          <thead className={HEAD}>
            <tr>
              <th className="px-4 py-2 text-left font-medium">Column</th>
              <th className="hidden px-4 py-2 text-left font-medium md:table-cell">Values</th>
              <th className="hidden px-4 py-2 text-right font-medium sm:table-cell">Nulls</th>
              <th className="px-4 py-2 text-right font-medium">Size</th>
              <th className="hidden px-4 py-2 text-left font-medium lg:table-cell">Stored with</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {shown.map((column, index) => (
              // Nothing stops a writer from using a name twice.
              <ColumnRow key={`${column.path} ${index}`} column={column} total={total} />
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

/** What a Parquet file's footer says. */
export function FileDetails(props: Props) {
  const { file } = props
  return (
    <>
      <Facts file={file} />
      {file.row_groups.length > 0 && <RowGroups groups={file.row_groups} />}
      <Columns {...props} />
    </>
  )
}
