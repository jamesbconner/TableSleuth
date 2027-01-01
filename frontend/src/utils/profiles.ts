import type { ColumnProfile } from '@/api/types'

/** Tells the columns that were read last from those of earlier times, which are newest first. */
export function byRun(profiles: ColumnProfile[]): {
  newest: ColumnProfile[]
  earlier: ColumnProfile[]
} {
  const time = ({ read_at: at }: ColumnProfile) => Date.parse(at)
  const last = Math.max(...profiles.map(time))
  return {
    newest: profiles.filter((each) => time(each) === last),
    earlier: profiles
      .filter((each) => time(each) !== last)
      .sort((first, second) => time(second) - time(first)),
  }
}
