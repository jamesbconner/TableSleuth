import type { Snapshot } from '@/api/types'

/** The address of a comparison of two versions of a table. */
export function compareAddress(id: number, before: string, after: string): string {
  return `/tables/${id}/compare?before=${before}&after=${after}`
}

/** The address of a speed test of two versions of a table. */
export function speedAddress(id: number, before: string, after: string): string {
  return `/tables/${id}/speed?before=${before}&after=${after}`
}

/** Rows that are stored in a version but deleted, or null when that isn't known. */
export function deletedRows({ stored_rows: stored, rows }: Snapshot): number | null {
  return stored === null || rows === null ? null : stored - rows
}
