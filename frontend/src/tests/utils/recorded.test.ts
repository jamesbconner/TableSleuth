import { expect, test } from 'vitest'
import { readRecorded } from '@/utils/recorded'

test('the names of Iceberg, Spark and delta-rs are put in words', () => {
  const same = [
    { 'deleted-data-files': '3' },
    { numRemovedFiles: '3' },
    { num_removed_files: '3' },
  ] as Record<string, string>[]
  for (const each of same) {
    expect(readRecorded(each)).toEqual({ changes: [['Data files removed', '3']], others: [] })
  }
})

test('unknown names, and values that are no numbers, stay as they are', () => {
  const recorded = { 'app-id': 'local-1', 'added-records': '1.5', numAddedBytes: '9'.repeat(16) }
  expect(readRecorded(recorded)).toEqual({ changes: [], others: Object.entries(recorded) })
})
