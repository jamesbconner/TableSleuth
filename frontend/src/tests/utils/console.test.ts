import { expect, test } from 'vitest'
import type { LibraryTable } from '@/api/types'
import { nameFor, wrongNames } from '@/utils/consoleTables'
import { toCsv } from '@/utils/csv'

test('CSV keeps every value apart', () => {
  const column = (name: string, can_show = true) => ({ name, type: 'VARCHAR', can_show })
  expect(
    toCsv({
      columns: [column('a,b'), column('c'), column('place', false)],
      rows: [
        ['say "x"', null, null],
        ['two\nlines', '', null],
      ],
    }),
  ).toBe('"a,b",c,place\r\n"say ""x""",,not shown\r\n"two\nlines","",not shown\r\n')
})

test('names of tables', () => {
  const named = (name: string) => ({ name }) as LibraryTable
  expect(nameFor(named('sales.orders'), [])).toBe('orders')
  expect(nameFor(named('sales.orders'), ['Orders', 'orders_2'])).toBe('orders_3')
  expect(nameFor(named('/lake/2026 data/'), [])).toBe('_2026_data')
  expect(nameFor(named('...'), [])).toBe('data')
  expect(wrongNames(['a', '_b2'])).toBeNull()
  expect(wrongNames(['a', 'A'])).toMatch(/own/)
  expect(wrongNames(['2a'])).toMatch(/digit/)
  expect(wrongNames([''])).toMatch(/letters/)
})
