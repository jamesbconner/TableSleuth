const NUMBER = new Intl.NumberFormat('en-US')
const SIZE = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 3 })
const UNITS = ['bytes', 'KB', 'MB', 'GB', 'TB', 'PB']

/** A count, or "Unknown" when the table doesn't say. */
export function formatCount(value: number | null | undefined): string {
  return value == null ? 'Unknown' : NUMBER.format(value)
}

/** A size in units of 1000, as storage is billed. */
export function formatBytes(value: number | null | undefined): string {
  if (value == null) return 'Unknown'
  let unit = 0
  let size = value
  // Rounds first, so that 999,999 bytes are 1 MB and not 1,000 KB.
  while (unit < UNITS.length - 1 && Number(size.toPrecision(3)) >= 1000) {
    size /= 1000
    unit += 1
  }
  return `${SIZE.format(size)} ${UNITS[unit]}`
}
