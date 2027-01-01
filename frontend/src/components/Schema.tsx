import type { LibraryTable, SchemaStep } from '@/api/types'
import { Columns } from '@/components/Columns'
import { SchemaChanges } from '@/components/SchemaChanges'
import { Badge } from '@/components/ui/Badge'
import { TextLink } from '@/components/ui/TextLink'
import { useSchema } from '@/hooks/useSchema'
import { formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'

const WHEN: Record<SchemaStep['when'], string> = {
  first: 'First version',
  oldest: 'Oldest known version',
  in: 'In',
  by: 'By',
  after: 'After',
}

const EXPLAINED: Partial<Record<SchemaStep['when'], string>> = {
  by: 'Versions just before this one have not been read, so it can have changed earlier.',
  after: 'This version still has the older schema.',
}

function Step({ id, step }: { id: number; step: SchemaStep }) {
  const { when, snapshot_id: snapshot, committed_at: time, changes } = step
  return (
    <li className="px-4 py-3 text-sm text-gray-700 dark:text-gray-300">
      <p className="flex flex-wrap items-baseline gap-x-2">
        <span>{WHEN[when]}</span>
        {snapshot && (
          <TextLink
            to={`/tables/${id}/files?version=${snapshot}`}
            className="font-mono text-xs break-all"
          >
            {snapshot}
          </TextLink>
        )}
        {time && (
          <time dateTime={time} className="text-xs text-gray-600 dark:text-gray-400">
            {new Date(time).toLocaleString()}
          </time>
        )}
      </p>
      {EXPLAINED[when] && (
        <p className="text-xs text-gray-600 dark:text-gray-400">{EXPLAINED[when]}</p>
      )}
      {changes.length > 0 && <SchemaChanges changes={changes} />}
      {changes.length === 0 && when !== 'first' && when !== 'oldest' && (
        <p className="mt-1.5">Changed in a way that TableSleuth doesn’t describe.</p>
      )}
    </li>
  )
}

/** The columns now, and how they changed. */
export function Schema({ table, inspecting }: { table: LibraryTable; inspecting: boolean }) {
  const { data, error } = useSchema(table.id)
  if (error) {
    return (
      <p role="alert" className={`mt-6 ${NOTE}`}>
        The schema could not be loaded ({error.message}).
      </p>
    )
  }
  if (!data) return <p className={`mt-6 ${NOTE}`}>Loading…</p>
  if (data.steps.length === 0) {
    return (
      <p className={`mt-6 ${NOTE}`}>
        {inspecting ? 'Reading the schema…' : 'No schema yet. Inspect the table to read it.'}
      </p>
    )
  }
  const count = data.steps.length - 1
  return (
    <>
      <section className="mt-6" aria-labelledby="columns">
        <h2 id="columns" className={HEADING}>
          Columns
        </h2>
        <Columns columns={data.columns} />
      </section>
      <section className="mt-8" aria-labelledby="changes">
        <h2 id="changes" className={`flex items-center gap-2 ${HEADING}`}>
          Changes <Badge tone="neutral">{formatCount(count)}</Badge>
        </h2>
        <p className={`mt-1 ${NOTE}`}>
          {count === 0
            ? 'The schema is the same in every version that is known.'
            : 'Newest first, in the versions that lead to the current one.'}
        </p>
        <ol className="card mt-3 divide-y">
          {data.steps.map((step) => (
            <Step key={`${step.when} ${step.snapshot_id}`} id={table.id} step={step} />
          ))}
        </ol>
      </section>
    </>
  )
}
