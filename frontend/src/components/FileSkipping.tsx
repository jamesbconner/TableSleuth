import { useState, type FormEvent } from 'react'
import type { ParquetFile, SkipCheck, Task } from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Select } from '@/components/ui/Select'
import { useSkipping } from '@/hooks/useSkipping'
import { isActive } from '@/hooks/useTasks'
import type { Owner } from '@/utils/parquetLink'
import { formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const LABEL = 'flex flex-col gap-1 text-xs text-gray-600 dark:text-gray-400'

function share(part: number, whole: number): string {
  const percent = (100 * part) / whole
  if (percent > 0 && percent < 0.1) return 'less than 0.1%'
  return `${percent.toFixed(percent === 0 || percent === 100 ? 0 : 1)}%`
}

function groups(count: number): string {
  return `${formatCount(count)} ${count === 1 ? 'row group' : 'row groups'}`
}

/** What each step rules out, of what the ones before it left. */
function steps(found: SkipCheck): [name: string, says: string][] {
  const { row_groups: all, by_limits: byLimits, by_bloom_filter: byFilter } = found
  const left = all - byLimits
  const none = 'Nothing is left to check'
  return [
    ['Smallest and largest values', `Rule out ${formatCount(byLimits)} of ${groups(all)}`],
    [
      'Bloom filters',
      left === 0
        ? none
        : found.with_bloom_filter === 0
          ? `None in the ${groups(left)} left`
          : `Rule out ${formatCount(byFilter)} of ${groups(found.with_bloom_filter)}`,
    ],
    [
      'Page indexes',
      left === byFilter
        ? none
        : found.with_page_index === 0
          ? `None in the ${groups(left - byFilter)} left`
          : `Rule out ${formatCount(found.by_page_index)} of ${formatCount(found.pages)} ${found.pages === 1 ? 'page' : 'pages'}`,
    ],
  ]
}

function Result({ found, task }: { found: SkipCheck; task: Task }) {
  const { column, value } = task.arguments
  return (
    <div className="card mt-3 px-4 py-3 text-sm text-gray-700 dark:text-gray-300">
      <h3>
        Looking for{' '}
        <span className="font-mono text-xs break-all">
          {column} = {value || 'empty text'}
        </span>
      </h3>
      <p className="mt-1 text-base font-medium text-gray-900 dark:text-gray-100">
        {found.rows_left === 0
          ? 'The value is not in this file, and no rows have to be read to know that'
          : `${formatCount(found.rows_left)} of ${formatCount(found.rows)} rows have to be read (${share(found.rows_left, found.rows)})`}
      </p>
      <dl className="mt-2 divide-y">
        {steps(found).map(([name, says]) => (
          <div key={name} className="py-1.5 sm:flex sm:justify-between sm:gap-4">
            <dt>{name}</dt>
            <dd className="text-gray-900 tabular-nums dark:text-gray-100">{says}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

interface FormProps {
  names: string[]
  start: ReturnType<typeof useSkipping>['start']
}

function SkipForm({ names, start }: FormProps) {
  const [column, setColumn] = useState(names[0])
  const [value, setValue] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    start.mutate({ column, value })
  }

  return (
    <form onSubmit={submit} className="mt-3 flex flex-wrap items-end gap-3">
      <label className={LABEL}>
        Column to look in
        <Select
          className="max-w-72"
          value={column}
          onChange={(event) => setColumn(event.target.value)}
        >
          {names.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </Select>
      </label>
      <label className={LABEL}>
        Value to look for
        <Input
          className="w-48"
          maxLength={200}
          value={value}
          onChange={(event) => setValue(event.target.value)}
        />
      </label>
      <Button type="submit" disabled={start.isPending}>
        Check
      </Button>
    </form>
  )
}

/** Tells how much of a file a query for one value can leave out. */
export function FileSkipping({ file, owner }: { file: ParquetFile; owner: Owner }) {
  const { task, found, error, start } = useSkipping(file.path, owner)
  // Without the columns that only have others inside.
  const names = file.names.filter((name) => file.columns.some(({ path }) => path === name))
  if (names.length === 0) return null
  return (
    <section className="mt-6" aria-labelledby="skipping">
      <h2 id="skipping" className="text-sm font-medium text-gray-900 dark:text-gray-100">
        What can be skipped
      </h2>
      <p className={`mt-1 ${NOTE}`}>
        How much of this file a query for one value has to read, going by the notes in the file. Not
        every engine uses all of them.
      </p>
      {task && isActive(task) ? (
        <RunningTask task={task} label="Progress of the check" />
      ) : (
        <SkipForm names={names} start={start} />
      )}
      {start.error && (
        <p role="alert" className={ERROR}>
          This could not be started: {start.error.message}.
        </p>
      )}
      {task?.status === 'failed' && (
        <p className={ERROR}>The file could not be checked: {task.progress_message}.</p>
      )}
      {error && (
        <p role="alert" className={ERROR}>
          The result could not be loaded ({error.message}).
        </p>
      )}
      {task && found && <Result found={found} task={task} />}
    </section>
  )
}
