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

const TIMES: [ms: number, name: string][] = [
  [86_400_000, 'day'],
  [3_600_000, 'hour'],
  [60_000, 'minute'],
  [1000, 'second'],
  [1, 'millisecond'],
]

/** A length of time, in the largest unit that needs no fraction. */
export function formatDuration(ms: number): string {
  const [size, name] = TIMES.find(([each]) => ms % each === 0) ?? TIMES[TIMES.length - 1]
  const count = ms / size
  return `${NUMBER.format(count)} ${name}${count === 1 ? '' : 's'}`
}

/** A part of a column's range, such as "1 to 20". */
export function formatRange({ first, last }: { first: string; last: string }): string {
  return first === last ? first : `${first} to ${last}`
}
