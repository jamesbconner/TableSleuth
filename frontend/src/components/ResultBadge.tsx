import type { LibraryTable } from '@/api/types'
import { Badge, type Tone } from '@/components/ui/Badge'
import { useLostCatalogs } from '@/hooks/useLostCatalogs'

const RESULTS: Record<LibraryTable['report']['result'], [Tone, string]> = {
  readable: ['seafoam', 'Readable'],
  limited: ['ember', 'With limits'],
  unreadable: ['ember', 'Not readable'],
}

/** Whether a table could be read the last time, and still has a catalog to read it from. */
export function ResultBadge({ table }: { table: LibraryTable }) {
  const isLost = useLostCatalogs([table]).tables.length > 0
  const [tone, label] =
    table.check_error || isLost
      ? (['ember', 'Can’t be opened'] as const)
      : RESULTS[table.report.result]
  return <Badge tone={tone}>{label}</Badge>
}
