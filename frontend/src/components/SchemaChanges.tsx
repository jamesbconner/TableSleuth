import type { SchemaChange } from '@/api/types'

const MONO = 'font-mono text-xs break-all text-gray-900 dark:text-gray-100'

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

/** What changed from one schema to another. */
export function SchemaChanges({ changes }: { changes: SchemaChange[] }) {
  return (
    <ul className="mt-1.5 space-y-1">
      {changes.map((change) => (
        <li key={`${change.kind} ${change.column}`} className="break-words">
          {change.column && <span className={MONO}>{change.column}</span>}{' '}
          {CHANGES[change.kind](change)}
        </li>
      ))}
    </ul>
  )
}
