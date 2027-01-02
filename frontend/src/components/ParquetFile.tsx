import { useId, useState } from 'react'
import type {
  ParquetColumn,
  ParquetFile,
  ParquetShapes,
  ParquetVariant,
  VariantField,
  RowGroup,
} from '@/api/types'
import { FileMap } from '@/components/FileMap'
import { ParquetColumnDetails } from '@/components/ParquetColumnDetails'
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
function ratio(packed: number, unpacked: number): string {
  const times = (unpacked / packed).toFixed(1)
  return packed === 0 || Number(times) <= 1 ? 'not smaller' : `${times}× smaller`
}

function Facts({ file }: { file: ParquetFile }) {
  const { row_groups: groups } = file
  const packed = groups.reduce((sum, { bytes }) => sum + bytes, 0)
  const unpacked = groups.reduce((sum, { unpacked_bytes: bytes }) => sum + bytes, 0)
  return (
    <dl className="card mt-4 divide-y">
      <Fact name="Size">
        {formatBytes(file.bytes)}
        {groups.length > 0 && (
          <span className={SMALL}>{ratio(packed, unpacked)} than unpacked</span>
        )}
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
      {/* The drawing has it otherwise. */}
      {!file.parts && <Fact name="Footer">{formatBytes(file.footer_bytes)}</Fact>}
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

function Shapes({ shapes }: { shapes: ParquetShapes }) {
  const { kinds, x, y, z } = shapes
  const axes = Object.entries({ x, y, z }).filter(([, range]) => range !== null)
  return (
    <span className="text-xs">
      {axes.map(([axis, range]) => (
        <span key={axis} className="block font-mono">
          {axis} {range?.[0]} <span className="font-sans">to</span> {range?.[1]}
        </span>
      ))}
      {kinds.length > 0 && <span className={SMALL}>{kinds.join(', ')}</span>}
    </span>
  )
}

function Limits({ column }: { column: ParquetColumn }) {
  const { smallest, largest, nulls, values, shapes } = column
  if (shapes) return <Shapes shapes={shapes} />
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

/** Which indexes a column has, and in how many of the row groups that are shown. */
function indexesOf(column: ParquetColumn, groups: number): string {
  const found: [name: string, count: number][] = [
    ['page index', column.page_index],
    ['bloom filter', column.bloom_filter],
  ]
  return found
    .filter(([, count]) => count > 0)
    .map(([name, count]) =>
      count === groups ? name : `${name} in ${formatCount(count)} of ${formatCount(groups)}`,
    )
    .join(', ')
}

interface ColumnRowProps {
  column: ParquetColumn
  total: number
  groups: number
}

function ColumnRow({ column, total, groups }: ColumnRowProps) {
  const indexes = indexesOf(column, groups)
  const [open, setOpen] = useState(false)
  const details = useId()
  const row = (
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
        {indexes && <span className={SMALL}>With {indexes}</span>}
        <span className="mt-1 block md:hidden">
          <Limits column={column} />
        </span>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={open ? details : undefined}
          aria-label={`Details of ${column.path}`}
          onClick={() => setOpen(!open)}
          className="mt-0.5 text-xs text-[var(--color-ocean-600)] hover:underline dark:text-[var(--color-ocean-300)]"
        >
          {open ? 'Hide details' : 'Details'}
        </button>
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
        {column.bytes > 0 && (
          <span className={SMALL}>{ratio(column.bytes, column.unpacked_bytes)}</span>
        )}
      </td>
      <td className="hidden px-4 py-2.5 align-top text-xs lg:table-cell">
        {column.compression.join(', ')}
        <span className={SMALL}>{column.encodings.join(', ')}</span>
      </td>
    </tr>
  )
  if (!open) return row
  return (
    <>
      {row}
      <tr id={details}>
        <td colSpan={5} className="bg-gray-50 px-4 py-3 dark:bg-gray-950">
          <ParquetColumnDetails column={column} />
        </td>
      </tr>
    </>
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
              <ColumnRow
                key={`${column.path} ${index}`}
                column={column}
                total={total}
                groups={group === '' ? groups.length : 1}
              />
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

/** How many of a field's values are not in its own column. */
function elsewhere({ values, other_values: others }: VariantField): string | null {
  if (values === null || others === null || others === 0) return null
  return values === 0
    ? 'Its values have another type, so they are in the part without types'
    : `${formatCount(others)} of ${formatCount(values + others)} values have another type, and are in the part without types`
}

function Variant({ variant }: { variant: ParquetVariant }) {
  const { path, bytes, fields } = variant
  // A writer can make a column, and then find no value that fits it.
  const used = fields.filter(({ values }) => values !== 0)
  const own = used.reduce((sum, field) => sum + field.bytes, 0)
  return (
    <div className="card mt-3 px-4 py-3 text-sm text-gray-700 dark:text-gray-300">
      <h3 className="font-mono text-xs break-all text-gray-900 dark:text-gray-100">{path}</h3>
      <p className="mt-1">
        {used.length === 0
          ? `No field has its values in a column of its own, so a query for one field reads all ${formatBytes(bytes)}.`
          : `${formatCount(used.length)} ${used.length === 1 ? 'field has its values in a column of its own' : 'fields have their values in columns of their own'}, with ${formatBytes(own)} of ${formatBytes(bytes)}. A query can read those without the rest.`}
      </p>
      {fields.length > 0 && (
        <ul className="mt-2 max-h-60 divide-y overflow-y-auto">
          {fields.map((field, index) => (
            <li key={index} className="flex items-baseline justify-between gap-4 py-1.5">
              <span className="min-w-0">
                <span className="font-mono text-xs break-all">
                  {field.name || 'the value itself'}
                </span>{' '}
                <span className="text-xs text-gray-600 dark:text-gray-400">{field.type}</span>
                {elsewhere(field) && <span className={SMALL}>{elsewhere(field)}</span>}
              </span>
              <span className="whitespace-nowrap tabular-nums">{formatBytes(field.bytes)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** Which fields of variants are stored as columns. */
function Variants({ variants }: { variants: ParquetVariant[] }) {
  return (
    <section className="mt-6" aria-labelledby="variants">
      <h2 id="variants" className={HEADING}>
        Fields in variant columns
      </h2>
      {variants.map((variant) => (
        <Variant key={variant.path} variant={variant} />
      ))}
    </section>
  )
}

/** What a Parquet file's footer says. */
export function FileDetails(props: Props) {
  const { file } = props
  return (
    <>
      <Facts file={file} />
      {file.parts && file.bytes > 0 && <FileMap {...props} parts={file.parts} />}
      {file.row_groups.length > 0 && <RowGroups groups={file.row_groups} />}
      <Columns {...props} />
      {file.variants.length > 0 && <Variants variants={file.variants} />}
    </>
  )
}
