import type { Sample } from '@/api/types'

/** Quoted when it has to be, and also when it is empty, so that it differs from null. */
function cell(value: string | null): string {
  if (value === null) return ''
  return value === '' || /[",\r\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value
}

/** Rows as CSV, with the names of the columns first. */
export function toCsv({ columns, rows }: Pick<Sample, 'columns' | 'rows'>): string {
  const shown = rows.map((row) =>
    row.map((value, index) => (columns[index].can_show ? value : 'not shown')),
  )
  return [columns.map((column) => column.name), ...shown]
    .map((row) => `${row.map(cell).join(',')}\r\n`)
    .join('')
}

/** Lets the browser save a text as a file. */
export function saveCsv(name: string, text: string) {
  // The mark tells Excel that it is UTF-8.
  const url = URL.createObjectURL(new Blob(['\uFEFF', text], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}
