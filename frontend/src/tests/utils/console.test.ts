import { findingsCsv } from '@/utils/findingsCsv'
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

test('CSV has no formulas, and keeps numbers', () => {
  const values = ['=1+1', '+a', '-a', '@a', '\t=1', '-1.5', '+2', '-1e-7', '1-1', '-1+cmd()']
  const columns = ['=b', 'c'].map((name) => ({ name, type: 'VARCHAR', can_show: true }))
  const [head, ...rows] = toCsv({ columns, rows: values.map((value) => [value, null]) }).split(
    '\r\n',
  )
  expect(head).toBe(`"'=b",c`)
  expect(rows.slice(0, -1)).toEqual([
    `"'=1+1",`,
    `"'+a",`,
    `"'-a",`,
    `"'@a",`,
    `"\t'=1",`,
    '-1.5,',
    '+2,',
    '-1e-7,',
    '1-1,',
    `"'-1+cmd()",`,
  ])
})

test('CSV has no formulas inside of a text either', () => {
  const column = { name: 'a', type: 'VARCHAR', can_show: true }
  const written = (value: string) => toCsv({ columns: [column], rows: [[value]] }).slice(3, -2)
  expect(written('x;=1+1')).toBe(`"x;'=1+1"`)
  expect(written('x\t=1+1')).toBe(`"x\t'=1+1"`)
  expect(written('x\n @a')).toBe(`"x\n' @a"`)
  expect(written('  =1+1')).toBe(`"'  =1+1"`)
  expect(written('x;"=1+1;')).toBe(`"x;'""=1+1;"`)
  expect(written('x; ""=1+1;')).toBe(`"x;' """"=1+1;"`)
  expect(written('＝1+1')).toBe(`"'＝1+1"`)
  expect(written('cold, -5; a=b')).toBe('"cold, -5; a=b"')
})

test('findings as CSV have exact numbers, and name what was not checked', () => {
  const time = '2026-12-30T12:00:00Z'
  const text = findingsCsv('=sales', {
    checked_at: time,
    unchecked: [{ title: 'Unused files', reason: 'No permission' }],
    findings: [
      {
        id: 1,
        rule: 'small_files',
        subject: '',
        level: 'high',
        state: 'dismissed',
        content: {
          title: 'Small files',
          evidence: [
            { label: 'Size', value: 1234567, unit: 'bytes' },
            { label: 'Part', value: 0.29999, unit: 'percent' },
            { label: 'Largest', value: '=day', unit: 'text' },
          ],
          limit: 'At least 10',
          why: 'Slow.',
          advice: 'Compact it.',
          command: "CALL x('a', 1)",
          athena: { text: 'OPTIMIZE x', note: 'It differs.' },
        },
        note: '=1+1',
        first_seen_at: time,
        last_seen_at: time,
        resolved_at: null,
      },
    ],
  })
  const [head, finding, unchecked, rest] = text.split('\r\n')
  expect(head.split(',')).toHaveLength(15)
  expect(finding).toBe(
    `"'=sales",Small files,,dismissed,high,"Size: 1234567 bytes; Part: 29.999%; Largest: =day",` +
      `At least 10,Slow.,Compact it.,"CALL x('a', 1)",OPTIMIZE x,"'=1+1",${time},${time},`,
  )
  expect(unchecked).toBe(`"'=sales",Unused files,,not checked,,,,No permission,,,,,,,`)
  expect(rest).toBe('')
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
