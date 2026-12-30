import { expect, test } from 'vitest'
import { formatBytes, formatCount } from '@/utils/format'

test.each([
  [0, '0 bytes'],
  [999, '999 bytes'],
  [1_000, '1 KB'],
  [999_499, '999 KB'],
  [999_999, '1 MB'],
  [15_910_233_924, '15.9 GB'],
  [2e18, '2,000 PB'],
  [null, 'Unknown'],
])('%s bytes', (value, text) => expect(formatBytes(value)).toBe(text))

test('counts have separators, and zero is not unknown', () => {
  expect(formatCount(600_037_902)).toBe('600,037,902')
  expect(formatCount(0)).toBe('0')
  expect(formatCount(null)).toBe('Unknown')
})
