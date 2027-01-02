import type { SnapshotFile } from '@/api/types'
import { formatBytes, formatCount } from './format'

/** What a kind of file is called, for one and for more. */
export const KINDS: Record<SnapshotFile['content'], [one: string, many: string]> = {
  data: ['data file', 'data files'],
  'position deletes': ['position delete file', 'position delete files'],
  'equality deletes': ['equality delete file', 'equality delete files'],
  'deletion vector': ['deletion vector', 'deletion vectors'],
}

export function kindName(kind: string, count: number): string {
  const names = KINDS[kind as SnapshotFile['content']]
  return `${formatCount(count)} ${names[count === 1 ? 0 : 1]}`
}

/** A path without the table's own folder, which is the same for every file. */
export function shortPath(path: string, location: string | null | undefined): string {
  const folder = location ? `${location.replace(/\/$/, '')}/` : ''
  return folder && path.startsWith(folder) ? path.slice(folder.length) : path
}

/** Sizes in words, from the smallest and largest number of bytes. Either can be empty. */
export function sizeLabel(min: string, max: string): string {
  const [from, to] = [min, max].map((each) => formatBytes(Number(each)))
  if (!min) return max ? `Under ${to}` : 'Any size'
  return max ? `${from} to ${to}` : `${from} or more`
}
