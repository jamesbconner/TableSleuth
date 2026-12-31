import clsx from 'clsx'
import { useState } from 'react'
import type { Sample, Task } from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { useSampleRows } from '@/hooks/useSample'
import type { useStart } from '@/hooks/useInspection'
import { isActive } from '@/hooks/useTasks'
import { formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const QUIET = 'text-gray-600 italic dark:text-gray-400'

/** More at once would be slow to draw and hard to read. */
const COLUMNS_SHOWN = 50
const NUMBERS = /^(U?(TINY|SMALL|BIG|HUGE)INT|U?INTEGER|FLOAT|DOUBLE|DECIMAL\(.*\))$/

type Column = Sample['columns'][number]

function isNumber({ type }: Column): boolean {
  return NUMBERS.test(type)
}

function Value({ value, column }: { value: string | null; column: Column }) {
  if (!column.can_show) return <span className={QUIET}>not shown</span>
  if (value === null) return <span className={QUIET}>null</span>
  if (value === '') return <span className={QUIET}>empty text</span>
  return value
}

function count(number: number, one: string, many: string): string {
  return `${formatCount(number)} ${number === 1 ? one : many}`
}

/** Which columns there are, as a sentence. */
function columnsShown(sample: Sample, found: number, filtered: boolean): string {
  const { columns, more_columns: more } = sample
  const all = columns.length + more
  if (filtered) {
    const first = found > COLUMNS_SHOWN ? `, the first ${COLUMNS_SHOWN} are shown` : ''
    return `${formatCount(found)} of ${count(all, 'column', 'columns')} match${first}`
  }
  if (found > COLUMNS_SHOWN) {
    return `The first ${COLUMNS_SHOWN} of ${formatCount(all)} columns. Filter to see others`
  }
  return count(all, 'column', 'columns')
}

function Rows({ sample }: { sample: Sample }) {
  const [text, setText] = useState('')
  const { columns, rows, more_columns: more } = sample
  const wanted = text.trim().toLowerCase()
  const found = columns
    .map((column, index) => ({ column, index }))
    .filter(({ column }) => column.name.toLowerCase().includes(wanted))
  const shown = found.slice(0, COLUMNS_SHOWN)
  return (
    <>
      {columns.length > 5 && (
        <Input
          type="search"
          aria-label="Filter columns"
          placeholder="Filter columns by name"
          className="mt-3 w-full sm:w-80"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
      )}
      <p className={`mt-3 ${NOTE}`} role="status">
        {count(rows.length, 'row', 'rows')}. {columnsShown(sample, found.length, wanted !== '')}.
        {more > 0 && ` Only the first ${formatCount(columns.length)} were read.`}
      </p>
      {shown.length > 0 && rows.length > 0 && (
        <div
          role="region"
          aria-label="Sample rows"
          // Reachable with the keyboard, to scroll it.
          tabIndex={0}
          className="card mt-3 max-h-[70vh] overflow-auto"
        >
          <table className="text-xs text-gray-700 dark:text-gray-300">
            <thead className="text-left text-gray-600 dark:text-gray-400">
              <tr>
                {shown.map(({ column, index }) => (
                  <th
                    key={index}
                    className={clsx(
                      'sticky top-0 border-b bg-white px-3 py-2 align-top font-normal dark:bg-gray-900',
                      isNumber(column) && 'text-right',
                    )}
                  >
                    <span className="block font-mono whitespace-nowrap text-gray-900 dark:text-gray-100">
                      {column.name}
                    </span>
                    <span className="block max-w-60 truncate" title={column.type}>
                      {column.type}
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {rows.map((row, number) => (
                <tr key={number}>
                  {shown.map(({ column, index }) => (
                    <td key={index} className="px-3 py-2 align-top font-mono tabular-nums">
                      <div
                        className={clsx(
                          'w-max max-w-80 break-words',
                          isNumber(column) && 'ml-auto',
                        )}
                      >
                        <Value value={row[index]} column={column} />
                      </div>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

interface Props {
  /** The newest task that read these rows. */
  task: Task | undefined
  start: ReturnType<typeof useStart>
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

/** Offers to read a few rows, and shows them. */
export function SampleRows({ task, start, children }: Props) {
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
      <div className="mt-3">
        <Button disabled={start.isPending} onClick={() => start.mutate()}>
          {sample ? 'Read again' : 'Read rows'}
        </Button>
      </div>
      {done && error && <p className={`mt-2 ${NOTE}`}>{error.message}.</p>}
      <Failure task={task} notStarted={start.error} />
      {sample && <Rows key={task?.id} sample={sample} />}
    </div>
  )
}
