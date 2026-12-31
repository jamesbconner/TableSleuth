import type { Finding } from '@/api/types'
import { Badge } from '@/components/ui/Badge'

const LABELS = { high: 'High', medium: 'Medium', low: 'Low' }

/** How bad an open finding is. */
export function LevelBadge({ level }: { level: Finding['level'] }) {
  return <Badge tone={level === 'low' ? 'neutral' : 'ember'}>{LABELS[level]}</Badge>
}
