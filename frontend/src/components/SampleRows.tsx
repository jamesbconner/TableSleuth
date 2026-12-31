import type { Task } from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { RowTable } from '@/components/RowTable'
import { Button } from '@/components/ui/Button'
import { useSampleRows } from '@/hooks/useSample'
import type { useStart } from '@/hooks/useInspection'
import { isActive } from '@/hooks/useTasks'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'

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
      {sample && <RowTable key={task?.id} sample={sample} label="Sample rows" />}
    </div>
  )
}
