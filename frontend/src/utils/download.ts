import type { LibraryTable } from '@/api/types'

const ASK_ABOVE_BYTES = 1_000_000_000

/** The most that has to be downloaded from S3, or null when it is somewhere else. */
export type Download = number | 'unknown' | null

/** Whether to ask the user before reading that much. */
export function isLarge(download: Download): boolean {
  return download === 'unknown' || (download !== null && download > ASK_ABOVE_BYTES)
}

/** What reading this many bytes of a table means for the connection. */
export function downloadOf(table: LibraryTable, bytes: number | null | undefined): Download {
  const { source, report } = table
  const place = source.kind === 'path' ? source.path : report.location
  // An unknown place can be on S3.
  return !place || /^s3/i.test(place) ? (bytes ?? 'unknown') : null
}
