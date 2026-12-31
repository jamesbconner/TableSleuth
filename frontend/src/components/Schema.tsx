import { useState } from 'react'
import type { LibraryTable, SchemaChange, SchemaStep, TableColumn } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Input } from '@/components/ui/Input'
import { TextLink } from '@/components/ui/TextLink'
import { useSchema } from '@/hooks/useSchema'
import { formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'
const MONO = 'font-mono text-xs break-all text-gray-900 dark:text-gray-100'

function Columns({ columns }: { columns: TableColumn[] }) {
  const [text, setText] = useState('')
  const wanted = text.trim().toLowerCase()
  const found = columns.filter((each) =>
    [each.path, each.type, each.comment].some((part) => part?.toLowerCase().includes(wanted)),
  )
  return (
    <>
      <Input
        type="search"
        aria-label="Filter columns"
        placeholder="Filter by name, type or comment"
        className="mt-3 w-full sm:w-80"
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <p className={`mt-3 ${NOTE}`} role="status">
        {wanted
          ? `${formatCount(found.length)} of ${formatCount(columns.length)} match`
          : `${formatCount(columns.length)} ${columns.length === 1 ? 'column' : 'columns'}, with those inside others`}
      </p>
      {found.length > 0 && (
        <table className="card mt-3 w-full text-sm text-gray-700 dark:text-gray-300">
          <thead className="border-b text-left text-xs text-gray-600 dark:text-gray-400">
            <tr>
              <th className="px-4 py-2 font-medium">Column</th>
              <th className="px-4 py-2 font-medium">Type</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {found.map((each) => (
              <tr key={each.path}>
                <th scope="row" className="px-4 py-2.5 text-left align-top font-normal">
                  <span className={MONO}>{each.path}</span>
                  {each.comment && (
                    <span className="block text-xs break-words text-gray-600 dark:text-gray-400">
                      {each.comment}
                    </span>
                  )}
                </th>
                <td className="px-4 py-2.5 align-top">
                  <span className="font-mono text-xs break-words">{each.type}</span>
                  {each.required && (
                    <span className="block text-xs text-gray-600 dark:text-gray-400">required</span>
                  )}
                  {each.default !== null && (
                    <span className="block text-xs break-words text-gray-600 dark:text-gray-400">
                      default {each.default || 'empty text'}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}

/** Says what a change did, after the name of the column. */
const CHANGES: Record<SchemaChange['kind'], (change: SchemaChange) => string> = {
  added: ({ after }) => `added as ${after}`,
  dropped: ({ before }) => `dropped, was ${before}`,
  renamed: ({ before }) => `renamed from ${before}`,
  type: ({ before, after }) => `changed from ${before} to ${after}`,
  required: () => 'now required',
  optional: () => 'no longer required',
  comment: ({ after }) => (after ? `comment is now “${after}”` : 'comment removed'),
  default: ({ after }) => (after === null ? 'default removed' : `default is now ${after}`),
  reordered: () => 'Columns were put in another order',
}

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
      {changes.length > 0 && (
        <ul className="mt-1.5 space-y-1">
          {changes.map((change) => (
            <li key={`${change.kind} ${change.column}`} className="break-words">
              {change.column && <span className={MONO}>{change.column}</span>}{' '}
              {CHANGES[change.kind](change)}
            </li>
          ))}
        </ul>
      )}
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
