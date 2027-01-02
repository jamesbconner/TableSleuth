import type { ColumnSearches, TableColumn } from '@/api/types'

export type ColumnSearch = ColumnSearches['columns'][number]
/** As in the schema, the fastest to search first, or the largest first. */
export type ColumnOrder = 'schema' | 'files' | 'size'

/** Puts what is known about searches beside each column, and the columns in order. */
export function orderColumns(columns: TableColumn[], searches: ColumnSearch[], order: ColumnOrder) {
  // By the id where there is one, because a column can have been renamed since.
  const key = ({ id, path }: { id: number | null; path: string }) => (id === null ? path : `#${id}`)
  const known = new Map(searches.map((each) => [key(each), each]))
  const rows = columns.map((column) => ({ column, search: known.get(key(column)) }))
  if (order === 'files') {
    // One with only nulls is no help, so it comes after those that can be searched.
    const files = ({ search }: (typeof rows)[number]) => search?.files || Infinity
    rows.sort((a, b) => (files(a) === files(b) ? 0 : files(a) - files(b)))
  }
  if (order === 'size') {
    rows.sort((a, b) => (b.search?.bytes ?? -1) - (a.search?.bytes ?? -1))
  }
  return rows
}
