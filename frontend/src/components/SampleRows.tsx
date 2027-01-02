import { useState } from 'react'
import type { Task } from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { ColumnChoice } from '@/components/ColumnChoice'
import { RowTable } from '@/components/RowTable'
import { Button } from '@/components/ui/Button'
import { Select } from '@/components/ui/Select'
import { useSampleRows, type useSampleTable } from '@/hooks/useSample'
import { isActive } from '@/hooks/useTasks'
import { formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'

const COUNTS = [10, 100, 1000]

interface Props {
  /** The newest task that read these rows. */
  task: Task | undefined
  start: ReturnType<typeof useSampleTable>
  /** The columns to choose from. Missing when they are not known. */
  names?: string[]
  /** What is read, shown before the button. */
  children: string
}

function Failure({ task, notStarted }: { task: Task | undefined; notStarted: Error | null }) {
  if (notStarted) {
    return (
      <p role="alert" className={ERROR}>
        This could not be started: {notStarted.message}.
      </p>
    )
  }
  if (task?.status !== 'failed') return null
  return <p className={ERROR}>The rows could not be read: {task.progress_message}.</p>
}

interface ChoicesProps {
  names: string[]
  /** Whether there are rows already. */
  again: boolean
  start: Props['start']
  rows: number
  setRows: (rows: number) => void
  columns: string[] | null
  setColumns: (columns: string[] | null) => void
}

/** What to read, and the button that does it. */
function Choices({ names, again, start, rows, setRows, columns, setColumns }: ChoicesProps) {
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      <Select
        aria-label="Rows"
        value={rows}
        onChange={(event) => setRows(Number(event.target.value))}
      >
        {COUNTS.map((count) => (
          <option key={count} value={count}>
            {formatCount(count)} rows
          </option>
        ))}
      </Select>
      {names.length > 1 && <ColumnChoice names={names} chosen={columns} onChoose={setColumns} />}
      <Button
        disabled={start.isPending || columns?.length === 0}
        onClick={() => start.mutate({ rows, columns })}
      >
        {again ? 'Read again' : 'Read rows'}
      </Button>
    </div>
  )
}

/** Offers to read a few rows, and shows them. */
export function SampleRows({ task, start, names = [], children }: Props) {
  const [rows, setRows] = useState(100)
  const [columns, setColumns] = useState<string[] | null>(null)
  const { data: sample, error, isPending } = useSampleRows(task)
  if (task && isActive(task)) return <RunningTask task={task} label="Progress of the sample" />

  const done = task?.status === 'completed'
  if (done && isPending) return <p className={`mt-3 ${NOTE}`}>Loading…</p>
  return (
    <div className="mt-3">
      <p className={NOTE}>
        {children} Long values are cut, and end with “…”.
        {sample && ` Read ${new Date(sample.read_at).toLocaleString()}.`}
      </p>
      <Choices
        names={names}
        again={!!sample}
        start={start}
        {...{ rows, setRows, columns, setColumns }}
      />
      {done && error && <p className={`mt-2 ${NOTE}`}>{error.message}.</p>}
      <Failure task={task} notStarted={start.error} />
      {sample && <RowTable key={task?.id} sample={sample} label="Sample rows" />}
    </div>
  )
}
