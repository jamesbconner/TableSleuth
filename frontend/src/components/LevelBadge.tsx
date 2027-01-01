import type { Finding } from '@/api/types'
import { Badge, type Tone } from '@/components/ui/Badge'
import { formatCount } from '@/utils/format'

type Level = Finding['level']

const LEVELS: Record<Level, [tone: Tone, label: string]> = {
  high: ['strong', 'High'],
  medium: ['sand', 'Medium'],
  low: ['neutral', 'Low'],
}

/** How bad an open finding is. */
export function LevelBadge({ level }: { level: Level }) {
  const [tone, label] = LEVELS[level]
  return <Badge tone={tone}>{label}</Badge>
}

/** How many findings there are of each level, the worst first. */
export function LevelCounts({ levels }: { levels: Record<Level, number> }) {
  return (['high', 'medium', 'low'] as const)
    .filter((level) => levels[level] > 0)
    .map((level) => (
      <Badge key={level} tone={LEVELS[level][0]}>
        {formatCount(levels[level])} {level}
      </Badge>
    ))
}
