import clsx from 'clsx'
import { useId, useState } from 'react'
import type { Task, TaskEvent } from '@/api/types'
import { isActive, useCancelTask, useDeleteTask, useTaskLog } from '@/hooks/useTasks'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'
import { ProgressBar, type ProgressTone } from './ui/ProgressBar'
import { TextLink } from './ui/TextLink'

const TYPE_LABELS: Record<string, string> = {
  test: 'Test task',
  inspect: 'Inspection',
  read_older_versions: 'Older versions',
  list_files: 'File list',
  sample: 'Sample rows',
  sample_file: 'Sample rows of a file',
  profile: 'Column profile',
  profile_file: 'Column profile of a file',
  speed_test: 'Speed test',
  run_query: 'SQL query',
  check_file: 'Index check of a file',
  find_unused_files: 'Unused files',
}

const STATUS: Record<Task['status'], { label: string; tone: ProgressTone }> = {
  pending: { label: 'Waiting', tone: 'neutral' },
  running: { label: 'Running', tone: 'ocean' },
  completed: { label: 'Completed', tone: 'seafoam' },
  failed: { label: 'Failed', tone: 'ember' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
}

const LEVELS: Record<TaskEvent['level'], string> = {
  info: 'text-gray-700 dark:text-gray-300',
  warning: 'text-[var(--color-ember-700)] dark:text-[var(--color-ember-300)]',
  error: 'font-medium text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]',
}

function TaskLog({ id, live, active }: { id: number; live: boolean; active: boolean }) {
  const { data: events, error } = useTaskLog(id, live)

  if (error) return <p>The log could not be loaded ({error.message}).</p>
  if (!events) return <p>Loading…</p>
  if (events.length === 0) return <p>{active ? 'Nothing logged yet.' : 'Nothing was logged.'}</p>
  return (
    <ol className="max-h-64 overflow-y-auto font-mono space-y-0.5">
      {events.map((event, index) => (
        // The log only grows, so a line keeps its position.
        <li key={index} className="flex gap-3">
          <time dateTime={event.time} className="tabular-nums">
            {new Date(event.time).toLocaleTimeString()}
          </time>
          <span className={clsx('min-w-0 break-words', LEVELS[event.level])}>{event.message}</span>
        </li>
      ))}
    </ol>
  )
}

function Progress({ task, label, withBar }: { task: Task; label: string; withBar: boolean }) {
  const { completed_at: ended } = task
  return (
    <>
      {withBar && (
        <ProgressBar
          label={`${label} ${task.id} progress`}
          value={task.progress_current}
          max={task.progress_total}
          tone={STATUS[task.status].tone}
        />
      )}
      <p className="mt-1.5 text-xs text-gray-600 dark:text-gray-400">
        {task.progress_message && `${task.progress_message} · `}
        Started {new Date(task.created_at).toLocaleString()}
        {ended && ` · Ended ${new Date(ended).toLocaleTimeString()}`}
      </p>
    </>
  )
}

export function TaskCard({ task, live }: { task: Task; live: boolean }) {
  const [logOpen, setLogOpen] = useState(false)
  const logId = useId()
  const cancel = useCancelTask()
  const remove = useDeleteTask()

  const label = TYPE_LABELS[task.task_type] ?? task.task_type
  const status = STATUS[task.status]
  const active = isActive(task)
  const error = cancel.error ?? remove.error
  // One line is enough for what is over and went well.
  const isShort = task.status === 'completed' || task.status === 'cancelled'
  const ended = task.completed_at

  return (
    <li className="card px-4 py-3 text-sm" aria-label={`${label} ${task.id}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2 className="font-medium text-gray-900 dark:text-gray-100">
          {label} <span className="font-normal text-gray-500 dark:text-gray-400">#{task.id}</span>
        </h2>
        {task.table_id !== null && (
          <TextLink to={`/tables/${task.table_id}`} className="min-w-0 break-words">
            {task.table_name}
          </TextLink>
        )}
        <Badge tone={status.tone}>{status.label}</Badge>
        <div className="ml-auto flex items-center gap-1">
          {isShort && ended && (
            <time dateTime={ended} className="mr-2 text-xs text-gray-600 dark:text-gray-400">
              {new Date(ended).toLocaleString()}
            </time>
          )}
          <Button
            variant="quiet"
            aria-expanded={logOpen}
            aria-controls={logId}
            onClick={() => setLogOpen(!logOpen)}
          >
            {logOpen ? 'Hide log' : 'Show log'}
          </Button>
          {active ? (
            <Button
              variant="quiet"
              disabled={cancel.isPending}
              onClick={() => cancel.mutate(task.id)}
            >
              Cancel
            </Button>
          ) : (
            <Button
              variant="quiet"
              disabled={remove.isPending}
              onClick={() => remove.mutate(task.id)}
            >
              Delete
            </Button>
          )}
        </div>
      </div>

      {(!isShort || logOpen) && <Progress task={task} label={label} withBar={!isShort} />}
      {error && (
        <p role="alert" className={clsx('mt-1 text-xs', LEVELS.error)}>
          {error.message}
        </p>
      )}
      <div id={logId} className="mt-2 text-xs text-gray-600 dark:text-gray-400" hidden={!logOpen}>
        {logOpen && <TaskLog id={task.id} live={live} active={active} />}
      </div>
    </li>
  )
}
