import clsx from 'clsx'
import { useId, useState } from 'react'
import type { Task, TaskEvent } from '@/api/types'
import { useCancelTask, useDeleteTask, useTaskLog } from '@/hooks/useTasks'
import { Button } from './ui/Button'

const TYPE_LABELS: Record<string, string> = { test: 'Test task' }

const STATUS = {
  pending: {
    label: 'Waiting',
    badge: 'bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300',
    bar: 'bg-gray-400',
  },
  running: {
    label: 'Running',
    badge:
      'bg-[var(--color-ocean-100)] text-[var(--color-ocean-800)] dark:bg-[var(--color-ocean-900)] dark:text-[var(--color-ocean-200)]',
    bar: 'bg-[var(--color-ocean-500)]',
  },
  completed: {
    label: 'Completed',
    badge:
      'bg-[var(--color-seafoam-100)] text-[var(--color-seafoam-800)] dark:bg-[var(--color-seafoam-900)] dark:text-[var(--color-seafoam-200)]',
    bar: 'bg-[var(--color-seafoam-500)]',
  },
  failed: {
    label: 'Failed',
    badge:
      'bg-[var(--color-ember-100)] text-[var(--color-ember-800)] dark:bg-[var(--color-ember-900)] dark:text-[var(--color-ember-200)]',
    bar: 'bg-[var(--color-ember-500)]',
  },
  cancelled: {
    label: 'Cancelled',
    badge: 'bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300',
    bar: 'bg-gray-400',
  },
}

const LEVELS: Record<TaskEvent['level'], string> = {
  info: 'text-gray-700 dark:text-gray-300',
  warning: 'text-[var(--color-ember-700)] dark:text-[var(--color-ember-300)]',
  error: 'font-medium text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]',
}

function TaskLog({ id, live }: { id: number; live: boolean }) {
  const { data: events, error } = useTaskLog(id, live)

  if (error) return <p>The log could not be loaded ({error.message}).</p>
  if (!events) return <p>Loading…</p>
  if (events.length === 0) return <p>Nothing logged yet.</p>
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

export function TaskCard({ task, live }: { task: Task; live: boolean }) {
  const [logOpen, setLogOpen] = useState(false)
  const logId = useId()
  const cancel = useCancelTask()
  const remove = useDeleteTask()

  const label = TYPE_LABELS[task.task_type] ?? task.task_type
  const status = STATUS[task.status]
  const active = task.status === 'pending' || task.status === 'running'
  const error = cancel.error ?? remove.error

  return (
    <li className="card px-4 py-3 text-sm" aria-label={`${label} ${task.id}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2 className="font-medium text-gray-900 dark:text-gray-100">
          {label} <span className="font-normal text-gray-500 dark:text-gray-400">#{task.id}</span>
        </h2>
        <span className={clsx('rounded px-2 py-0.5 text-xs font-medium', status.badge)}>
          {status.label}
        </span>
        <div className="ml-auto flex gap-1">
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

      {task.progress_total > 0 && (
        <progress
          aria-label={`${label} ${task.id} progress`}
          value={task.progress_current}
          max={task.progress_total}
          className="sr-only"
        />
      )}
      {task.progress_total > 0 && (
        <div aria-hidden className="mt-2 h-1.5 rounded-full bg-gray-200 dark:bg-gray-800">
          <div
            className={clsx('h-full rounded-full transition-[width] duration-300', status.bar)}
            style={{ width: `${(100 * task.progress_current) / task.progress_total}%` }}
          />
        </div>
      )}

      <p className="mt-1.5 text-xs text-gray-600 dark:text-gray-400">
        {task.progress_message && `${task.progress_message} · `}
        Started {new Date(task.created_at).toLocaleString()}
        {task.completed_at && ` · Ended ${new Date(task.completed_at).toLocaleTimeString()}`}
      </p>
      {error && (
        <p role="alert" className={clsx('mt-1 text-xs', LEVELS.error)}>
          {error.message}
        </p>
      )}
      <div id={logId} className="mt-2 text-xs text-gray-600 dark:text-gray-400" hidden={!logOpen}>
        {logOpen && <TaskLog id={task.id} live={live} />}
      </div>
    </li>
  )
}
