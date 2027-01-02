import type { Snapshot } from '@/api/types'
import { formatCount, formatPart } from './format'

/** The address of a comparison of two versions of a table. */
export function compareAddress(id: number, before: string, after: string): string {
  return `/tables/${id}/compare?before=${before}&after=${after}`
}

/** The address of a speed test of two versions of a table. */
export function speedAddress(id: number, before: string, after: string): string {
  return `/tables/${id}/speed?before=${before}&after=${after}`
}

/** How many rows of a version are deleted but still stored, with their share. */
export function deletedText({ deleted_rows: deleted, stored_rows: stored, rows }: Snapshot) {
  if (deleted === null || stored === null) return 'Unknown'
  if (deleted === 0) return 'None'
  const text = `${formatCount(deleted)} (${formatPart(deleted, stored)})`
  return rows === null ? `At most ${text}` : text
}
