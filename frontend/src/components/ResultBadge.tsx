import type { LibraryTable } from '@/api/types'
import { Badge, type Tone } from '@/components/ui/Badge'
import { useLostCatalogs } from '@/hooks/useLostCatalogs'

const RESULTS: Record<LibraryTable['report']['result'], [Tone, string]> = {
  readable: ['seafoam', 'Readable'],
  limited: ['ember', 'With limits'],
  unreadable: ['ember', 'Not readable'],
}

type Result = LibraryTable['report']['result']

/** Whether a table can be read, when it was just opened. */
export function ReportBadge({ result }: { result: Result }) {
  const [tone, label] = RESULTS[result]
  return <Badge tone={tone}>{label}</Badge>
}

/** Whether a table could be read the last time, and still has a catalog to read it from. */
export function ResultBadge({ table }: { table: LibraryTable }) {
  const isLost = useLostCatalogs([table]).tables.length > 0
  if (table.check_error || isLost) return <Badge tone="ember">Can’t be opened</Badge>
  return <ReportBadge result={table.report.result} />
}
