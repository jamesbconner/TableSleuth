import type { Dashboard, LibraryTable } from '@/api/types'
import { FORMATS } from '@/utils/formats'
import { sourceLabel } from '@/utils/source'

export const SORTS = ['name', 'format', 'catalog', 'rows', 'files', 'bytes', 'findings'] as const
export type SortColumn = (typeof SORTS)[number]

export interface Sorting {
  column: SortColumn
  descending: boolean
}

export type Levels = Pick<Dashboard['by_table'][number], 'low' | 'medium' | 'high'>

const NONE: Levels = { low: 0, medium: 0, high: 0 }

/** The open findings of a table, or nothing when it was not checked. */
export function levelsOf(id: number, dashboard: Dashboard | undefined): Levels | undefined {
  const found = dashboard?.by_table.find((each) => each.table_id === id)
  const isChecked = dashboard && !dashboard.not_checked.some((each) => each.table_id === id)
  // One that can't be opened any more can still have findings from before.
  return found ?? (isChecked ? NONE : undefined)
}

/** Words and numbers to compare by, the most important first. Empty when it is not known. */
function valuesOf(
  { id, name, source, report }: LibraryTable,
  column: SortColumn,
  dashboard: Dashboard | undefined,
): (string | number)[] | undefined {
  switch (column) {
    case 'name':
      return [name]
    case 'format':
      return [FORMATS[report.format]]
    case 'catalog':
      return [source.kind === 'catalog' ? source.catalog : sourceLabel(source)]
    case 'findings': {
      const levels = levelsOf(id, dashboard)
      return levels && [levels.high, levels.medium, levels.low]
    }
    default: {
      const value = report[column]
      return value == null ? undefined : [value]
    }
  }
}

function compare(one: string | number, other: string | number): number {
  return typeof one === 'number' && typeof other === 'number'
    ? one - other
    : String(one).localeCompare(String(other), 'en', { numeric: true })
}

/** Sorts tables by a column. What is not known comes last in both directions. */
export function sortTables(
  tables: LibraryTable[],
  { column, descending }: Sorting,
  dashboard: Dashboard | undefined,
): LibraryTable[] {
  const values = new Map(tables.map((each) => [each, valuesOf(each, column, dashboard)]))
  return [...tables].sort((one, other) => {
    const [mine, theirs] = [values.get(one), values.get(other)]
    if (!mine || !theirs) {
      if (mine || theirs) return mine ? -1 : 1
      return compare(one.name, other.name)
    }
    const order = mine.map((value, index) => compare(value, theirs[index])).find((each) => each)
    return order ? (descending ? -order : order) : compare(one.name, other.name)
  })
}
