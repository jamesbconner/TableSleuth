import type { ConsoleTable, LibraryTable, Snapshot } from '@/api/types'
import { downloadOf, type Download } from './download'

/** A name for a table in SQL that none of the others has. */
export function nameFor(table: LibraryTable, taken: string[]): string {
  const last =
    table.name
      .split(/[./\\]/)
      .filter(Boolean)
      .pop() ?? ''
  const plain = last.replace(/\W+/g, '_').replace(/^(?=\d)/, '_') || 'data'
  const base = plain.slice(0, 50)
  const used = new Set(taken.map((name) => name.toLowerCase()))
  let name = base
  for (let number = 2; used.has(name.toLowerCase()); number += 1) name = `${base}_${number}`
  return name
}

/** What is wrong with the names of the chosen tables, or null. */
export function wrongNames(names: string[]): string | null {
  if (names.some((name) => !/^[A-Za-z_][A-Za-z0-9_]*$/.test(name))) {
    return 'A name in the query has only letters, digits and underscores, and starts with no digit'
  }
  if (new Set(names.map((name) => name.toLowerCase())).size < names.length) {
    return 'Each table needs a name of its own'
  }
  return null
}

/** The most that a query on these versions has to download. */
export function downloadOfAll(
  chosen: ConsoleTable[],
  tables: LibraryTable[],
  versions: Map<number, Snapshot[]>,
): Download {
  const each = chosen.map(({ table_id: id, snapshot_id: version }) => {
    const table = tables.find((one) => one.id === id)
    const bytes = versions.get(id)?.find((one) => one.snapshot_id === version)?.bytes
    return table ? downloadOf(table, bytes) : 'unknown'
  })
  if (each.includes('unknown')) return 'unknown'
  const known = each.filter((one) => typeof one === 'number')
  return known.length > 0 ? known.reduce((sum, one) => sum + one, 0) : null
}
