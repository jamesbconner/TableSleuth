const NUMBER = new Intl.NumberFormat('en-US')
const THREE_DIGITS = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 3 })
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
  return `${THREE_DIGITS.format(size)} ${UNITS[unit]}`
}

/** A time that was measured. */
export function formatTime(ms: number): string {
  return ms < 1000 ? `${THREE_DIGITS.format(ms)} ms` : `${THREE_DIGITS.format(ms / 1000)} s`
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

/** How much of something a count is, or nothing when there is nothing. */
export function formatPart(count: number, all: number): string {
  if (all === 0) return ''
  const percent = (count / all) * 100
  if (count > 0 && percent < 0.1) return 'less than 0.1%'
  // Never "100%" when some are left.
  if (count < all && percent > 99.9) return 'more than 99.9%'
  return `${Number(percent.toFixed(1))}%`
}

/** A part of a column's range, such as "1 to 20". */
export function formatRange({ first, last }: { first: string; last: string }): string {
  return first === last ? first : `${first} to ${last}`
}
