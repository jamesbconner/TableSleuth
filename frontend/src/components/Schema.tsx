import { useSearchParams } from 'react-router'
import type { LibraryTable, SchemaStep } from '@/api/types'
import { Columns } from '@/components/Columns'
import { SchemaChanges } from '@/components/SchemaChanges'
import { Badge } from '@/components/ui/Badge'
import { TextLink } from '@/components/ui/TextLink'
import { VersionChooser, VersionHead } from '@/components/VersionHead'
import { useColumnSearches, useSchema, useVersionSchema } from '@/hooks/useSchema'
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

/** The columns of the version that the address names. */
function ColumnsOfVersion({ table, version }: { table: LibraryTable; version: string }) {
  const { data, error } = useVersionSchema(table.id, version)
  const { data: searches } = useColumnSearches(table.id, version)
  return (
    <section className="mt-6" aria-labelledby="of-version">
      <VersionHead
        table={table}
        title="Columns"
        named={version}
        snapshot={error ? undefined : data?.snapshot}
        withGone
        withTable
        link={(shown) => (
          <TextLink to={`/tables/${table.id}/files?version=${shown}`}>Its files</TextLink>
        )}
      />
      {error && (
        <p role="alert" className={`mt-3 ${NOTE}`}>
          {error.message}.
        </p>
      )}
      {!error && !data && <p className={`mt-3 ${NOTE}`}>Loading…</p>}
      {!error && data && !data.columns && (
        <p className={`mt-3 ${NOTE}`}>
          {data.snapshot.totals === 'not_read' ? (
            <>
              This version has not been read yet.{' '}
              <TextLink to={`/tables/${table.id}/history`}>The history</TextLink> can read older
              versions.
            </>
          ) : (
            'The columns of this version are not known.'
          )}
        </p>
      )}
      {!error && data?.columns && (
        <>
          {searches === null && data.snapshot.in_table && (
            <p className={`mt-3 ${NOTE}`}>
              To see how many files a search opens,{' '}
              <TextLink to={`/tables/${table.id}/files?version=${version}`}>
                list the files of this version
              </TextLink>{' '}
              first.
            </p>
          )}
          <Columns columns={data.columns} searches={searches} />
        </>
      )}
    </section>
  )
}

/** The columns now or of any version, and how they changed. */
export function Schema({ table, inspecting }: { table: LibraryTable; inspecting: boolean }) {
  const { data, error } = useSchema(table.id)
  const { data: searches } = useColumnSearches(table.id, 'current')
  const [params] = useSearchParams()
  const version = params.get('version')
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
      {version ? (
        <ColumnsOfVersion table={table} version={version} />
      ) : (
        <section className="mt-6" aria-labelledby="columns">
          <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
            <h2 id="columns" className={HEADING}>
              Columns
            </h2>
            <VersionChooser table={table} version="" withGone withTable />
          </div>
          <Columns columns={data.columns} searches={searches} />
        </section>
      )}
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
