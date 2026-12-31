import { expect, test } from 'vitest'
import { stepLine } from '@/utils/trend'

test('a total holds until the next version', () => {
  expect(stepLine([0, 50, 100], [1, 4, 2], 4)).toBe('M0 75H50V0H100V50')
})

test('the line stops where a total is not known', () => {
  expect(stepLine([0, 25, 50, 100], [4, null, 2, 4], 4)).toBe('M0 0H25M50 50H100V0')
})

test('a table that was always empty is a line at the bottom', () => {
  expect(stepLine([0, 100], [0, 0], 0)).toBe('M0 100H100V100')
})
