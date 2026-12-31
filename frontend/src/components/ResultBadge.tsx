import type { LibraryTable } from '@/api/types'
import { Badge, type Tone } from '@/components/ui/Badge'

const RESULTS: Record<LibraryTable['report']['result'], [Tone, string]> = {
  readable: ['seafoam', 'Readable'],
  limited: ['ember', 'With limits'],
  unreadable: ['ember', 'Not readable'],
}

/** Whether a table could be read the last time. */
export function ResultBadge({ table }: { table: LibraryTable }) {
  const [tone, label] = table.check_error
    ? (['ember', 'Can’t be opened'] as const)
    : RESULTS[table.report.result]
  return <Badge tone={tone}>{label}</Badge>
}
