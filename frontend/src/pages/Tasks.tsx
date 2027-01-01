import { useSearchParams } from 'react-router'
import type { Task } from '@/api/types'
import { TaskCard } from '@/components/TaskCard'
import { Button } from '@/components/ui/Button'
import { PageHeading } from '@/components/ui/PageHeading'
import { Pages } from '@/components/ui/Pages'
import { Select } from '@/components/ui/Select'
import { TASKS_PAGE, useLiveTasks, useStartTestTask, useTaskSearch } from '@/hooks/useTasks'
import { formatCount } from '@/utils/format'
import { TASK_STATUS, TASK_TYPES } from '@/utils/taskNames'

const TYPES = Object.entries(TASK_TYPES).sort(([, first], [, second]) =>
  first.localeCompare(second),
)
const STATUSES = Object.entries(TASK_STATUS).map(([name, { label }]) => [name, label])

/** Which tasks are shown. It is in the address, where anything can be written. */
function useTaskFilter() {
  const [params, setParams] = useSearchParams()
  const known = (name: string, values: object) => {
    const value = params.get(name) ?? ''
    return Object.keys(values).includes(value) ? value : ''
  }

  /** Changes a filter, and goes back to the first page. */
  function change(name: 'status' | 'type', value: string) {
    setParams(
      (before) => {
        const after = new URLSearchParams(before)
        after.delete('page')
        if (value) after.set(name, value)
        else after.delete(name)
        return after
      },
      { replace: true },
    )
  }

  return {
    status: known('status', TASK_STATUS),
    type: known('type', TASK_TYPES),
    page: Math.max(1, Math.floor(Number(params.get('page'))) || 1),
    change,
    clear: () => setParams({}, { replace: true }),
  }
}

type Filter = ReturnType<typeof useTaskFilter>

function Filters({ status, type, change }: Filter) {
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      <Select
        aria-label="Kind of task"
        value={type}
        onChange={(event) => change('type', event.target.value)}
      >
        <option value="">All kinds</option>
        {TYPES.map(([name, label]) => (
          <option key={name} value={name}>
            {label}
          </option>
        ))}
      </Select>
      <Select
        aria-label="State"
        value={status}
        onChange={(event) => change('status', event.target.value)}
      >
        <option value="">Any state</option>
        {STATUSES.map(([name, label]) => (
          <option key={name} value={name}>
            {label}
          </option>
        ))}
      </Select>
    </div>
  )
}

function summarize(total: number, filtered: boolean): string {
  if (total > 0) return `${formatCount(total)} ${total === 1 ? 'task' : 'tasks'}`
  return filtered
    ? 'No task matches.'
    : 'No tasks yet. A test task counts to 20, to show that background work gets done.'
}

interface ListProps {
  tasks: Task[]
  live: boolean
}

function TaskList({ tasks, live }: ListProps) {
  return (
    <ul className="mt-3 space-y-2">
      {tasks.map((task) => (
        <TaskCard key={task.id} task={task} live={live} />
      ))}
    </ul>
  )
}

export default function Tasks() {
  const { live } = useLiveTasks()
  const filter = useTaskFilter()
  const { status, type, page } = filter
  const { data, error } = useTaskSearch(live, page, status, type)
  const startTest = useStartTestTask()
  const filtered = status !== '' || type !== ''

  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <PageHeading title="Tasks">Tasks</PageHeading>
        <Button
          disabled={startTest.isPending}
          // Otherwise the filters could hide it.
          onClick={() => startTest.mutate(undefined, { onSuccess: filter.clear })}
        >
          Run a test task
        </Button>
      </div>

      {(filtered || (data && data.total > 0)) && <Filters {...filter} />}
      <div className="mt-3 text-sm text-gray-600 dark:text-gray-400">
        {startTest.error && (
          <p role="alert">The test task could not be started: {startTest.error.message}.</p>
        )}
        {error && <p role="alert">The tasks could not be loaded ({error.message}).</p>}
        <p role="status">{data ? summarize(data.total, filtered) : !error && 'Loading…'}</p>
      </div>

      {data && <TaskList tasks={data.tasks} live={live} />}
      {data && <Pages page={page} pages={Math.ceil(data.total / TASKS_PAGE)} />}
    </>
  )
}
