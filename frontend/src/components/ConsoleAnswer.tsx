import type { ConsoleResult } from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { RowTable } from '@/components/RowTable'
import { Button } from '@/components/ui/Button'
import { useQueryResult } from '@/hooks/useConsole'
import { isActive } from '@/hooks/useTasks'
import { saveCsv, toCsv } from '@/utils/csv'
import { formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const QUIET = 'text-gray-600 dark:text-gray-400'
const ERROR = 'mt-3 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'

function Rows({ result, id }: { result: ConsoleResult; id: number }) {
  return (
    <>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className={NOTE}>
          Took {result.seconds.toFixed(result.seconds < 10 ? 2 : 0)} s.{' '}
          {result.more_rows &&
            `There are more rows than these ${formatCount(result.rows.length)}. `}
          Long values are cut, and end with “…”.
        </p>
        <Button variant="quiet" onClick={() => saveCsv(`query-${id}.csv`, toCsv(result))}>
          Save as CSV
        </Button>
        <p className={`basis-full text-xs ${QUIET}`}>
          In the CSV, an apostrophe stands before text that a spreadsheet would run as a formula.
        </p>
      </div>
      <RowTable sample={result} label="Result of the query" />
    </>
  )
}

/** What a query returned, or what went wrong. */
export function ConsoleAnswer({ queryId }: { queryId: number }) {
  const { task, result } = useQueryResult(queryId)
  const { data, error } = result
  if (!task) return <p className={`mt-3 ${NOTE}`}>The result is no longer kept. Run it again.</p>
  if (isActive(task)) return <RunningTask task={task} label="Progress of the query" />
  if (data?.error) {
    return (
      <div role="alert" className={ERROR}>
        <p>DuckDB could not run this query:</p>
        <pre className="card mt-2 overflow-auto px-4 py-3 font-mono text-xs whitespace-pre-wrap">
          {data.error}
        </pre>
      </div>
    )
  }
  if (task.status === 'cancelled') return <p className={`mt-3 ${NOTE}`}>Cancelled.</p>
  if (task.status === 'failed') {
    return (
      <p role="alert" className={ERROR}>
        This query failed: {task.progress_message}.
      </p>
    )
  }
  if (data) return <Rows key={task.id} result={data} id={queryId} />
  return <p className={`mt-3 ${NOTE}`}>{error ? `${error.message}. Run it again.` : 'Loading…'}</p>
}
