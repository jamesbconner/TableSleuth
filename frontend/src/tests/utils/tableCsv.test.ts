import { expect, test } from 'vitest'
import type { ColumnProfile, Snapshot, SnapshotFile, SpeedKind, SpeedTest } from '@/api/types'
import { filesCsv, historyCsv, profilesCsv, speedCsv } from '@/utils/tableCsv'

const TIME = '2026-12-30T12:00:00Z'

const SNAPSHOT: Snapshot = {
  snapshot_id: '3821550127947089987',
  parent_id: null,
  committed_at: TIME,
  operation: 'append',
  schema_id: 0,
  totals: 'known',
  data_files: 2,
  delete_files: 1,
  bytes: 1_234_567_890,
  stored_rows: 1000,
  rows: 990,
  deleted_rows: 10,
  in_table: true,
  is_current: false,
}

/** The only row of a file, by the names of its columns. Only for values without commas. */
function rowOf(text: string, line = 1): Record<string, string> {
  const lines = text.split('\r\n')
  const values = lines[line].split(',')
  const names = lines[0].split(',')
  expect(values).toHaveLength(names.length)
  return Object.fromEntries(names.map((name, index) => [name, values[index]]))
}

test('history has exact numbers, and says what is not known', () => {
  expect(rowOf(historyCsv('orders', [SNAPSHOT], []))).toEqual({
    Table: 'orders',
    Version: '3821550127947089987',
    'Made from': '',
    Written: TIME,
    Operation: 'append',
    Current: 'no',
    'Still in the table': 'yes',
    'Branches and tags': '',
    Totals: 'known',
    'Data files': '2',
    'Delete files': '1',
    Rows: '990',
    'Rows before deletes': '1000',
    'Deleted rows (at most)': '10',
    Bytes: '1234567890',
  })
  const unknown = { ...SNAPSHOT, totals: 'unavailable' as const, data_files: null, rows: null }
  expect(rowOf(historyCsv('orders', [unknown], null))).toMatchObject({
    'Branches and tags': 'not known',
    Totals: 'no longer available',
    'Data files': '',
    Rows: '',
  })
})

test('files keep what a deletion vector is for, and a path is no formula', () => {
  const file: SnapshotFile = {
    content: 'deletion vector',
    path: '=x.puffin',
    address: null,
    applies_to: 'data/a.parquet',
    format: 'PUFFIN',
    partition: [],
    partition_label: 'day is empty',
    rows: 3,
    bytes: 40,
  }
  expect(filesCsv([file]).split('\r\n')[1]).toBe(
    `deletion vector,"'=x.puffin",data/a.parquet,day is empty,PUFFIN,3,40`,
  )
})

test('a profile keeps all digits, and tells zero from nothing', () => {
  const profile: ColumnProfile = {
    name: 'amount',
    type: 'DOUBLE',
    rows: 1000,
    nulls: 0,
    distinct: 300,
    distinct_is_exact: false,
    smallest: '-1.5',
    largest: '40',
    not_finite: 0,
    average: 12.3456789,
    deviation: 2,
    quartiles: ['5.123456', '12', '20'],
    shortest: null,
    longest: null,
    empty: null,
    bins: [
      { first: '1', last: '20', count: 899 },
      { first: '21', last: '21', count: 1 },
    ],
    top: [
      { value: '12', count: 450 },
      { value: '', count: 1 },
    ],
    read_at: TIME,
  }
  expect(rowOf(profilesCsv('orders', '7', [profile]))).toMatchObject({
    Nulls: '0',
    'Different values': '300',
    'Different values are exact': 'no',
    Smallest: '-1.5',
    Average: '12.3456789',
    '25% are below (estimate)': '5.123456',
    'Shortest text': '',
    'Most common values': '"12: 450; empty text: 1"',
    Spread: '"1 to 20: 899; 21: 1"',
  })
  const nested = { ...profile, distinct: null, quartiles: null, bins: null, top: null }
  expect(rowOf(profilesCsv('a.parquet', null, [nested]))).toMatchObject({
    Version: '',
    'Different values': '',
    'Different values are exact': '',
    'Half are below (estimate)': '',
    'Most common values': '',
    Spread: '',
  })
})

test('a speed test has a row for each version, with every time', () => {
  const measured = {
    times_ms: [900.5, 1000],
    median_ms: 950.25,
    files: 24,
    row_groups: null,
    bytes: 5_000_000,
    requests: 48,
    answer: 990,
  }
  const found: SpeedTest = {
    id: 4,
    kind: 'find_rows',
    inputs: { column: 'id', comparison: '=', value: '5' },
    before: SNAPSHOT,
    after: { ...SNAPSHOT, snapshot_id: '2', stored_rows: null, deleted_rows: null },
    results: { before: measured, after: measured, same_answer: true, faster: 'after' },
    engine: 'DuckDB 2.0.1',
    created_at: TIME,
  }
  const kinds = [{ name: 'find_rows', label: 'Find rows' }] as SpeedKind[]
  const text = speedCsv('orders', [found], kinds)
  expect(rowOf(text)).toMatchObject({
    Query: 'Find rows',
    Condition: 'id = 5',
    Side: 'before',
    Version: '3821550127947089987',
    Faster: 'no',
    'Middle time in ms': '950.25',
    'All times in ms': '"900.5; 1000"',
    'Row groups read': '',
    'Deleted rows in the version (at most)': '10',
  })
  expect(rowOf(text, 2)).toMatchObject({
    Side: 'after',
    Version: '2',
    Faster: 'yes',
    'Deleted rows in the version (at most)': '',
  })
  const unclear = { ...found, results: { ...found.results, faster: null } }
  expect(rowOf(speedCsv('orders', [unclear], kinds)).Faster).toBe('not clear')
})
