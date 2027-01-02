import type { RowChanges } from '@/api/types'
import { RowTable, Value } from '@/components/RowTable'
import { Fact } from '@/components/ui/Fact'
import { Foldout } from '@/components/ui/Foldout'
import { formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const MONO = 'font-mono text-xs break-all text-gray-900 dark:text-gray-100'

type Row = RowChanges['changed_rows'][number]
type Column = RowChanges['columns'][number]

function Cell({ row, index, column }: { row: Row; index: number; column: Column }) {
  const [before, after] = [row.before[index], row.after[index]]
  if (!row.changed.includes(index)) return <Value value={after} column={column} />
  return (
    <>
      <span className="text-gray-600 dark:text-gray-400">
        <span className="sr-only">Before: </span>
        <Value value={before} column={column} />
      </span>
      <span aria-hidden> → </span>
      <span className="sr-only">, after: </span>
      <span className="font-semibold text-gray-900 dark:text-gray-100">
        <Value value={after} column={column} />
      </span>
      {before === after && <span className="block font-sans">Differs in a part not shown</span>}
    </>
  )
}

/** The changed rows, with the columns that identify them and those that changed. */
function ChangedTable({ found }: { found: RowChanges }) {
  const { columns, changed_rows: rows, key } = found
  const isShown = (name: string, index: number) =>
    key.includes(name) || rows.some((row) => row.changed.includes(index))
  const shown = columns
    .map((column, index) => ({ column, index }))
    .filter(({ column, index }) => isShown(column.name, index))
  return (
    <div
      role="region"
      aria-label="Changed rows"
      // Reachable with the keyboard, to scroll it.
      tabIndex={0}
      className="max-h-[70vh] overflow-auto rounded border"
    >
      <table className="w-full text-left text-xs text-gray-700 dark:text-gray-300">
        <thead>
          <tr>
            {shown.map(({ column, index }) => (
              <th
                key={index}
                className="sticky top-0 border-b bg-white px-3 py-2 font-mono font-normal whitespace-nowrap text-gray-900 dark:bg-gray-900 dark:text-gray-100"
              >
                {column.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((row, number) => (
            <tr key={number}>
              {shown.map(({ column, index }) => (
                <td key={index} className="px-3 py-2 align-top font-mono tabular-nums">
                  <div className="w-max max-w-96 break-words">
                    <Cell row={row} index={index} column={column} />
                  </div>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ColumnCounts({ columns }: { columns: RowChanges['changed_columns'] }) {
  return (
    <ul className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-gray-700 dark:text-gray-300">
      {columns.map(({ name, rows }) => (
        <li key={name}>
          <span className={MONO}>{name}</span> in {formatCount(rows)}
        </li>
      ))}
    </ul>
  )
}

function Title({ name, shown, all }: { name: string; shown: number; all: number }) {
  return (
    <span className="text-sm font-medium text-gray-900 dark:text-gray-100">
      {name}: {shown < all && 'some of '}
      {formatCount(all)}
    </span>
  )
}

/** How many rows changed between two versions, and some of them. */
export function ChangedRows({ found }: { found: RowChanges }) {
  const { added, removed, changed, key, not_compared: others, columns } = found
  const kinds = [
    { name: 'Added rows', all: added, rows: found.added_rows },
    { name: 'Removed rows', all: removed, rows: found.removed_rows },
  ].filter(({ all }) => all > 0)
  return (
    <>
      <dl className="card mt-3 divide-y">
        <Fact name="Added">{formatCount(added)}</Fact>
        <Fact name="Removed">{formatCount(removed)}</Fact>
        {changed !== null && <Fact name="Changed">{formatCount(changed)}</Fact>}
        {key.length > 0 && <Fact name="A row is identified by">{key.join(', ')}</Fact>}
        {others.length > 0 && <Fact name="Only in one version">{others.join(', ')}</Fact>}
      </dl>
      {kinds.length === 0 && !changed && (
        <p className={`mt-3 ${NOTE}`}>Both versions have the same rows.</p>
      )}
      {(kinds.length > 0 || !!changed) && (
        <div className="card mt-3 divide-y overflow-hidden">
          {!!changed && (
            <Foldout
              summary={
                <Title name="Changed rows" shown={found.changed_rows.length} all={changed} />
              }
            >
              <ColumnCounts columns={found.changed_columns} />
              <ChangedTable found={found} />
            </Foldout>
          )}
          {kinds.map(({ name, all, rows }) => (
            <Foldout key={name} summary={<Title name={name} shown={rows.length} all={all} />}>
              <RowTable
                label={name}
                sample={{ columns, rows, more_columns: found.more_columns, read_at: found.read_at }}
              />
            </Foldout>
          ))}
        </div>
      )}
    </>
  )
}
