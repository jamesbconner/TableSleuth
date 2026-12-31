import type { Inspection, LibraryTable, Task } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Notice } from '@/components/ui/Notice'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { isActive, useCancelTask } from '@/hooks/useTasks'
import { formatCount } from '@/utils/format'

/** How far a task of this table is, with a way to stop it. */
export function RunningTask({ task, label }: { task: Task; label: string }) {
  const cancel = useCancelTask()
  const { progress_current: current, progress_total: total } = task
  return (
    <div className="card mt-4 px-4 py-3 text-sm">
      <div className="flex items-center justify-between gap-4">
        <p role="status" className="text-gray-900 tabular-nums dark:text-gray-100">
          {task.status === 'pending' ? 'Waiting for a worker' : task.progress_message}
          {total > 0 && ` (${formatCount(current)} of ${formatCount(total)})`}
        </p>
        <Button variant="quiet" disabled={cancel.isPending} onClick={() => cancel.mutate(task.id)}>
          Cancel
        </Button>
      </div>
      <ProgressBar label={label} value={current} max={total} tone="ocean" />
    </div>
  )
}

interface Props {
  table: LibraryTable
  task: Task | undefined
  last: Inspection | null | undefined
}

/** The inspection that is running, or what went wrong in the last one. */
export function InspectionStatus({ table, task, last }: Props) {
  if (task && isActive(task)) return <RunningTask task={task} label="Inspection progress" />

  // A table that can't be opened says so itself.
  if (task?.status === 'failed' && task.progress_message !== table.check_error) {
    return <Notice>The last inspection failed: {task.progress_message}.</Notice>
  }
  if (task?.status === 'cancelled') {
    return <Notice>The last inspection was cancelled. What it had already read is kept.</Notice>
  }
  if (last?.result === 'partial') {
    return (
      <Notice>The last inspection could not read everything. {last.missing.join('. ')}.</Notice>
    )
  }
  return null
}
