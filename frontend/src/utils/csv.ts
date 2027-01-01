import type { Sample } from '@/api/types'

// Where a cell can start. In some countries a spreadsheet splits at semicolons, also inside of what
// is quoted here. Commas only split where the quotes count.
// Spaces and quotes can stand before the formula, and some spreadsheets also take the wide signs.
const FORMULA = /(^|[;\t\r\n])(?=(?:[^\S\t\r\n]|")*[=+\-@＝＋－＠])/g
const NUMBER = /^[+-]?(\d+(\.\d*)?|\.\d+)(e[+-]?\d+)?$/i

/** Keeps a spreadsheet from running a text as a formula. Anyone can have written it. */
function withoutFormulas(value: string): string {
  return NUMBER.test(value) ? value : value.replace(FORMULA, "$1'")
}

/** Quoted when it has to be, and also when it is empty, so that it differs from null. */
function cell(value: string | null): string {
  if (value === null) return ''
  const safe = withoutFormulas(value)
  return safe === '' || /[",;'\t\r\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe
}

/** Rows as CSV, with the names of the columns first. */
export function csvOf(names: string[], rows: (string | null)[][]): string {
  return [names, ...rows].map((row) => `${row.map(cell).join(',')}\r\n`).join('')
}

/** What a query returned, as CSV. */
export function toCsv({ columns, rows }: Pick<Sample, 'columns' | 'rows'>): string {
  const shown = rows.map((row) =>
    row.map((value, index) => (columns[index].can_show ? value : 'not shown')),
  )
  return csvOf(
    columns.map((column) => column.name),
    shown,
  )
}

/** Lets the browser save a text as a file. The name comes without ".csv". */
export function saveCsv(name: string, text: string) {
  // The mark tells Excel that it is UTF-8.
  const url = URL.createObjectURL(new Blob(['\uFEFF', text], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${name.replace(/[^\w.-]+/g, '-')}.csv`
  link.click()
  URL.revokeObjectURL(url)
}
