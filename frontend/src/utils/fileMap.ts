import type { ParquetFile } from '@/api/types'
import { formatBytes, formatCount } from './format'

type Part = NonNullable<ParquetFile['parts']>[number]

/** Something that is drawn on a bar. */
export interface Drawn {
  start: number
  bytes: number
  name: string
  kind: Part['kind']
  group: number | null
}

const NAMES: Record<Part['kind'], string> = {
  header: 'Header',
  'row group': 'Row group',
  'bloom filters': 'Bloom filters',
  'page indexes': 'Page indexes',
  footer: 'Footer',
  other: 'Not mentioned in the footer',
}

/** The narrowest that a part is drawn, in pixels. Indexes would often not be seen otherwise. */
export const NARROWEST = 2

/** How far from a part one can point and still mean it. */
const NEAR = 3

export function drawParts(parts: Part[]): Drawn[] {
  return parts.map(({ kind, start, bytes, row_group: group }) => ({
    ...{ kind, start, bytes, group },
    name: group === null ? NAMES[kind] : `Row group ${formatCount(group + 1)}`,
  }))
}

/** The columns at their places, or nothing when those are not known or are of several row groups. */
export function drawColumns({ columns }: ParquetFile): Drawn[] {
  return columns.flatMap(({ path, bytes, places }) =>
    places && bytes > 0
      ? [{ start: places.start, bytes, name: path, kind: 'row group' as const, group: null }]
      : [],
  )
}

/** What the parts of each kind add up to, in the order in which they come first. */
export function sumParts(parts: Part[]) {
  const sums = new Map<Part['kind'], { name: string; start: number; bytes: number }>()
  const groups = new Set(parts.flatMap(({ row_group: group }) => group ?? [])).size
  for (const { kind, start, bytes } of parts) {
    const sum = sums.get(kind) ?? { name: NAMES[kind], start, bytes: 0 }
    sums.set(kind, { ...sum, bytes: sum.bytes + bytes })
  }
  const data = sums.get('row group')
  if (data && groups > 1) data.name = `${formatCount(groups)} row groups`
  return [...sums].map(([kind, sum]) => ({ kind, ...sum }))
}

/**
 * The part that someone points at, or nothing between two parts.
 *
 * @param from Where the bar starts in the file, and `to` where it ends.
 * @param x How far from the left end of the bar, in pixels. The bar has this `width`.
 */
export function partAt(parts: Drawn[], from: number, to: number, x: number, width: number) {
  const scale = width / (to - from)
  let found: Drawn | undefined
  for (const part of parts) {
    const left = (part.start - from) * scale
    const right = left + Math.max(NARROWEST, part.bytes * scale)
    // Of a large part and a tiny one beside it, one means the tiny one.
    const near = x >= left - NEAR && x <= right + NEAR
    if (near && (!found || part.bytes < found.bytes)) found = part
  }
  return found
}

export function partText({ name, bytes, start }: Drawn): string {
  return `${name}: ${formatBytes(bytes)}, from byte ${formatCount(start)}`
}
