import type {
  ColumnProfile,
  Snapshot,
  SnapshotFile,
  SpeedKind,
  SpeedTest,
  TableRef,
} from '@/api/types'
import { csvOf } from './csv'
import { KINDS } from './files'
import { formatRange } from './format'

// All numbers are exact, where the pages round them.

type Cell = string | number | boolean | null

function rowsOf(names: string[], rows: Cell[][]): string {
  const text = (value: Cell) => {
    if (typeof value === 'boolean') return value ? 'yes' : 'no'
    return value === null ? null : `${value}`
  }
  return csvOf(
    names,
    rows.map((row) => row.map(text)),
  )
}

const TOTALS = { known: 'known', not_read: 'not read yet', unavailable: 'no longer available' }

/** Every version, and why one has no totals. The branches are null when they are not known. */
export function historyCsv(table: string, snapshots: Snapshot[], refs: TableRef[] | null): string {
  const names = (id: string) =>
    refs
      ?.filter((ref) => ref.snapshot_id === id)
      .map(({ kind, name }) => `${kind} ${name}`)
      .join('; ') || null
  return rowsOf(
    [
      'Table',
      'Version',
      'Made from',
      'Written',
      'Operation',
      'Current',
      'Still in the table',
      'Branches and tags',
      'Totals',
      'Data files',
      'Delete files',
      'Rows',
      'Rows before deletes',
      'Deleted rows (at most)',
      'Bytes',
    ],
    snapshots.map((each) => [
      table,
      each.snapshot_id,
      each.parent_id,
      each.committed_at,
      each.operation,
      each.is_current,
      each.in_table,
      refs ? names(each.snapshot_id) : 'not known',
      TOTALS[each.totals],
      each.data_files,
      each.delete_files,
      each.rows,
      each.stored_rows,
      each.deleted_rows,
      each.bytes,
    ]),
  )
}

/** Files with their paths as the table's metadata has them. */
export function filesCsv(files: SnapshotFile[]): string {
  return rowsOf(
    ['Kind', 'Path', 'Applies to', 'Partition', 'Format', 'Rows', 'Bytes'],
    files.map((each) => [
      KINDS[each.content][0],
      each.path,
      each.applies_to,
      each.partition_label || null,
      each.format,
      each.rows,
      each.bytes,
    ]),
  )
}

/** One row for each column. */
export function profilesCsv(place: string, version: string | null, found: ColumnProfile[]): string {
  return rowsOf(
    [
      'Profile of',
      'Version',
      'Column',
      'Type',
      'Rows',
      'Nulls',
      'Different values',
      'Different values are exact',
      'Smallest',
      'Largest',
      'Infinite or not a number',
      'Average',
      'Standard deviation',
      '25% are below (estimate)',
      'Half are below (estimate)',
      '75% are below (estimate)',
      'Shortest text',
      'Longest text',
      'Empty text',
      'Most common values',
      'Spread',
      'Read',
    ],
    found.map((each) => [
      place,
      version,
      each.name,
      each.type,
      each.rows,
      each.nulls,
      each.distinct,
      each.distinct === null ? null : each.distinct_is_exact,
      each.smallest,
      each.largest,
      each.not_finite,
      each.average,
      each.deviation,
      ...(each.quartiles ?? [null, null, null]),
      each.shortest,
      each.longest,
      each.empty,
      each.top?.map(({ value, count }) => `${value || 'empty text'}: ${count}`).join('; ') ?? null,
      each.bins?.map((bin) => `${formatRange(bin)}: ${bin.count}`).join('; ') ?? null,
      each.read_at,
    ]),
  )
}

/** Starts with the column, because a spreadsheet takes a lone "=" for a formula. */
function conditionOf({ column, comparison, value }: SpeedTest['inputs']): string | null {
  return comparison ? `${column} ${comparison} ${value || 'empty text'}` : null
}

/** Two rows for each test, one for each version. */
export function speedCsv(table: string, tests: SpeedTest[], kinds: SpeedKind[]): string {
  return rowsOf(
    [
      'Table',
      'Test',
      'Tested',
      'Query',
      'Column',
      'Condition',
      'SQL',
      'Side',
      'Version',
      'Written',
      'Faster',
      'Middle time in ms',
      'All times in ms',
      'Files read',
      'Row groups read',
      'Bytes read',
      'Requests to storage',
      'Deleted rows in the version (at most)',
      'Result',
      'Result is the same',
      'Engine',
    ],
    tests.flatMap((test) =>
      (['before', 'after'] as const).map((side) => {
        const { results, inputs } = test
        const measured = results[side]
        return [
          table,
          test.id,
          test.created_at,
          kinds.find((each) => each.name === test.kind)?.label ?? test.kind,
          inputs.column ?? null,
          conditionOf(inputs),
          inputs.sql ?? null,
          side,
          test[side].snapshot_id,
          test[side].committed_at,
          results.faster === null ? 'not clear' : results.faster === side,
          measured.median_ms,
          measured.times_ms.join('; '),
          measured.files,
          measured.row_groups,
          measured.bytes,
          measured.requests,
          test[side].deleted_rows,
          measured.answer,
          results.same_answer,
          test.engine,
        ]
      }),
    ),
  )
}
