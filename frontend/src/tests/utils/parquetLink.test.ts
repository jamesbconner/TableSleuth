import { expect, test } from 'vitest'
import { parentOf } from '@/utils/parquetLink'

test.each([
  ['s3://lake/a/b.parquet', 's3://lake/a'],
  ['s3://lake/a/', 's3://lake'],
  ['s3://lake', undefined],
  ['s3://lake/', undefined],
  ['/tables/a/b', '/tables/a'],
  ['/tables', undefined],
  ['D:\\lake\\a', 'D:\\lake'],
  ['file:///lake/a', 'file:///lake'],
])('the folder of %s', (path, folder) => {
  expect(parentOf(path)).toBe(folder)
})
