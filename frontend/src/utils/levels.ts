import { formatCount } from '@/utils/format'

/** Findings by how bad they are, such as "1 high, 60 low". Empty without any. */
export function formatLevels(levels: { low: number; medium: number; high: number }): string {
  return (['high', 'medium', 'low'] as const)
    .filter((level) => levels[level] > 0)
    .map((level) => `${formatCount(levels[level])} ${level}`)
    .join(', ')
}
