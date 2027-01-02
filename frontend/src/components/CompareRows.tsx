import { useState } from 'react'
import type { LibraryTable, RowsToRead, TableComparison, Task } from '@/api/types'
import { ChangedRows } from '@/components/ChangedRows'
import { ColumnChoice } from '@/components/ColumnChoice'
import { RunningTask } from '@/components/InspectionStatus'
import { LargeRead } from '@/components/LargeRead'
import { Button } from '@/components/ui/Button'
import { useReturnFocus } from '@/hooks/useReturnFocus'
import { useCompareRows, useRowChanges } from '@/hooks/useRowChanges'
import { isActive } from '@/hooks/useTasks'
import { downloadOf, isLarge } from '@/utils/download'
import { formatBytes, formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'

/** What has to be read, as a sentence. */
function amount({ files, bytes, every_file: everyFile, times }: RowsToRead): string {
  const what = everyFile
    ? `all ${formatCount(files)} data files of both versions`
    : files === 1
      ? 'the one data file that differs'
      : `the ${formatCount(files)} data files that differ`
  return `This reads ${what}, ${formatBytes(bytes)}, up to ${times} times.`
}

interface FormProps {
  table: LibraryTable
  toRead: RowsToRead
  again: boolean
  start: ReturnType<typeof useCompareRows>
  /** The columns that identify a row. */
  keys: string[]
  setKeys: (keys: string[]) => void
}

/** Chooses what identifies a row, and asks first when it can mean a large download. */
function Form({ table, toRead, again, start, keys, setKeys }: FormProps) {
  const [asking, setAsking] = useState(false)
  const { button, close } = useReturnFocus()
  const { bytes, times, columns } = toRead
  const download = downloadOf(table, bytes * times)

  function begin() {
    setAsking(false)
    start.mutate(keys)
  }

  return (
    <>
      <p className={`mt-1 ${NOTE}`}>
        {amount(toRead)} If you say which columns identify a row, such as an id, a row with other
        values counts as changed. Otherwise it counts as one removed and one added.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {columns.length > 1 && (
          <ColumnChoice
            names={columns}
            chosen={keys}
            onChoose={(chosen) => setKeys(chosen ?? columns)}
            label={
              keys.length > 0 ? `Identified by ${keys.join(', ')}` : 'Columns that identify a row'
            }
          />
        )}
        {!asking && (
          <Button
            ref={button}
            disabled={start.isPending}
            onClick={() => (isLarge(download) ? setAsking(true) : begin())}
          >
            {again ? 'Compare again' : 'Compare the rows'}
          </Button>
        )}
      </div>
      {asking && (
        <LargeRead
          download={download}
          note={`That is each of these files, ${times} times.`}
          onDone={(go) => (go ? begin() : close(() => setAsking(false)))}
        />
      )}
      {start.error && (
        <p role="alert" className={ERROR}>
          This could not be started: {start.error.message}.
        </p>
      )}
    </>
  )
}

/** Why the rows can't or needn't be compared. */
function whyNot({ before, after, rows_to_read: toRead }: TableComparison): string | null {
  if (toRead === null) {
    return 'To compare the rows, compare the files first. That shows which of them have to be read.'
  }
  if (toRead.files === 0) return 'Both have the same files, and so the same rows.'
  if (before.in_table && after.in_table) return null
  return 'The table no longer has both versions to read.'
}

interface Props {
  table: LibraryTable
  comparison: TableComparison
  /** The newest task that compared the rows of these versions. */
  task: Task | undefined
}

/** Offers to find the rows that changed, and shows them. */
export function CompareRows({ table, comparison, task }: Props) {
  const { before, after, rows_to_read: toRead } = comparison
  const start = useCompareRows(table.id, before.snapshot_id, after.snapshot_id)
  const { data: found, error } = useRowChanges(task)
  // Until others are chosen, those of the newest comparison.
  const [chosen, setChosen] = useState<string[] | null>(null)
  const last = task?.arguments.key
  const keys = chosen ?? (last ? (JSON.parse(last) as string[]) : [])
  const reason = whyNot(comparison)
  if (reason || !toRead) return <p className={`mt-1 ${NOTE}`}>{reason}</p>
  if (task && isActive(task)) {
    return <RunningTask task={task} label="Progress of comparing the rows" />
  }
  return (
    <>
      <Form
        table={table}
        toRead={toRead}
        again={!!found}
        start={start}
        keys={keys}
        setKeys={setChosen}
      />
      {error && <p className={`mt-2 ${NOTE}`}>{error.message}.</p>}
      {task?.status === 'failed' && !start.error && (
        <p className={ERROR}>The rows could not be compared: {task.progress_message}.</p>
      )}
      {found && (
        <>
          <ChangedRows key={task?.id} found={found} />
          <p className={`mt-2 ${NOTE}`}>
            Read {new Date(found.read_at).toLocaleString()}, and kept for an hour. Long values are
            cut, and end with “…”.
          </p>
        </>
      )}
    </>
  )
}
