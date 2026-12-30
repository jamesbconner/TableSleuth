import type { LibraryTable } from '@/api/types'
import { Badge, type Tone } from '@/components/ui/Badge'

const RESULTS: Record<LibraryTable['report']['result'], [Tone, string]> = {
  readable: ['seafoam', 'Readable'],
  limited: ['ember', 'With limits'],
  unreadable: ['ember', 'Not readable'],
}

/** What the latest check said about a table. */
export function ResultBadge({ table }: { table: LibraryTable }) {
  const [tone, label] = table.check_error
    ? (['ember', 'Check failed'] as const)
    : RESULTS[table.report.result]
  return <Badge tone={tone}>{label}</Badge>
}
