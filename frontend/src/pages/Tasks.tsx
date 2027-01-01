import { TaskCard } from '@/components/TaskCard'
import { Button } from '@/components/ui/Button'
import { TASK_LIMIT, useLiveTasks, useStartTestTask, useTasks } from '@/hooks/useTasks'
import { PageHeading } from '@/components/ui/PageHeading'

export default function Tasks() {
  const { live } = useLiveTasks()
  const { data: tasks, error } = useTasks(live)
  const startTest = useStartTestTask()

  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <PageHeading title="Tasks">Tasks</PageHeading>
        <Button disabled={startTest.isPending} onClick={() => startTest.mutate()}>
          Run a test task
        </Button>
      </div>

      <div className="mt-1 text-sm text-gray-600 dark:text-gray-400">
        {startTest.error && (
          <p role="alert">The test task could not be started: {startTest.error.message}.</p>
        )}
        {error && <p role="alert">The tasks could not be loaded ({error.message}).</p>}
        {!error && !tasks && <p>Loading…</p>}
        {tasks?.length === 0 && (
          <p>No tasks yet. A test task counts to 20, to show that background work gets done.</p>
        )}
        {tasks?.length === TASK_LIMIT && <p>Showing the newest {TASK_LIMIT}.</p>}
      </div>

      <ul className="mt-4 space-y-2">
        {tasks?.map((task) => (
          <TaskCard key={task.id} task={task} live={live} />
        ))}
      </ul>
    </>
  )
}
