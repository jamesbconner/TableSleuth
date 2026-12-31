import type { ConsoleTable, LibraryTable, Snapshot } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Select } from '@/components/ui/Select'
import { nameFor } from '@/utils/consoleTables'

const LABEL = 'flex min-w-0 flex-col gap-1 text-xs text-gray-600 dark:text-gray-400'
export const MOST_TABLES = 10

function describe(snapshot: Snapshot): string {
  const time = new Date(snapshot.committed_at).toLocaleString()
  const current = snapshot.is_current ? 'Current, ' : ''
  return `${current}${time} (${snapshot.snapshot_id})`
}

interface RowProps {
  chosen: ConsoleTable
  table: LibraryTable | undefined
  versions: Snapshot[] | undefined
  onChange: (changed: ConsoleTable) => void
  onRemove: () => void
}

function ChosenTable({ chosen, table, versions, onChange, onRemove }: RowProps) {
  const listed = versions?.some((each) => each.snapshot_id === chosen.snapshot_id)
  return (
    <li className="flex flex-wrap items-end gap-3 px-4 py-3">
      <p className="basis-full text-sm font-medium break-all text-gray-900 dark:text-gray-100">
        {table?.name ?? 'A table that is no longer in the library'}
      </p>
      <label className={LABEL}>
        Name in the query
        <Input
          className="w-48 font-mono"
          spellCheck={false}
          maxLength={63}
          value={chosen.name}
          onChange={(event) => onChange({ ...chosen, name: event.target.value })}
        />
      </label>
      <label className={LABEL}>
        Version
        <Select
          className="max-w-full"
          value={chosen.snapshot_id}
          onChange={(event) => onChange({ ...chosen, snapshot_id: event.target.value })}
        >
          {!listed && (
            <option value={chosen.snapshot_id}>{chosen.snapshot_id || 'Loading…'}</option>
          )}
          {versions?.map((each) => (
            <option key={each.snapshot_id} value={each.snapshot_id}>
              {describe(each)}
            </option>
          ))}
        </Select>
      </label>
      <Button variant="quiet" aria-label={`Leave out ${chosen.name}`} onClick={onRemove}>
        Leave out
      </Button>
    </li>
  )
}

interface Props {
  chosen: ConsoleTable[]
  tables: LibraryTable[]
  versions: Map<number, Snapshot[]>
  onChange: (chosen: ConsoleTable[]) => void
}

/** Chooses tables from the library, with a version and a name for each. */
export function ConsoleTables({ chosen, tables, versions, onChange }: Props) {
  // Without an inspection there is no version to choose.
  const usable = tables.filter((table) => table.report.result !== 'unreadable')

  function add(id: string) {
    const table = tables.find((each) => `${each.id}` === id)
    if (!table) return
    const taken = chosen.map((each) => each.name)
    onChange([...chosen, { name: nameFor(table, taken), table_id: table.id, snapshot_id: '' }])
  }

  return (
    <div className="mt-3">
      {chosen.length > 0 && (
        <ul className="card mb-3 divide-y">
          {chosen.map((each, index) => (
            <ChosenTable
              key={index}
              chosen={each}
              table={tables.find((table) => table.id === each.table_id)}
              versions={versions.get(each.table_id)}
              onChange={(changed) =>
                onChange(chosen.map((other, at) => (at === index ? changed : other)))
              }
              onRemove={() => onChange(chosen.filter((_, at) => at !== index))}
            />
          ))}
        </ul>
      )}
      {chosen.length < MOST_TABLES && (
        <Select
          aria-label="Add a table"
          className="max-w-full"
          value=""
          onChange={(event) => add(event.target.value)}
        >
          <option value="">Add a table…</option>
          {usable.map((table) => (
            <option key={table.id} value={table.id}>
              {table.name}
            </option>
          ))}
        </Select>
      )}
    </div>
  )
}
