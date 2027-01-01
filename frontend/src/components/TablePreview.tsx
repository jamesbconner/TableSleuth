import type { TablePreview as Preview, TableSource } from '@/api/types'
import { Columns } from '@/components/Columns'
import { ReportBadge } from '@/components/ResultBadge'
import { TableFacts } from '@/components/TableFacts'
import { Fact } from '@/components/ui/Fact'
import { Notice } from '@/components/ui/Notice'
import { useTablePreview } from '@/hooks/useConnections'

function lastChange({ changed_at: time, report }: Preview): string {
  if (time) return new Date(time).toLocaleString()
  // An Iceberg table without a snapshot was created, but nothing was written to it.
  return report.format === 'iceberg' ? 'Nothing was written yet' : 'Unknown'
}

/** What a table is, for deciding whether to add it. */
export function TablePreview({ source }: { source: TableSource }) {
  const { data, error } = useTablePreview(source)
  if (error) {
    return (
      <p
        role="alert"
        className="mt-3 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]"
      >
        {error.message}.
      </p>
    )
  }
  if (!data) {
    return (
      <p role="status" className="mt-3 text-sm text-gray-600 dark:text-gray-400">
        Reading the table…
      </p>
    )
  }
  const { report, columns } = data
  return (
    <>
      <p className="mt-3">
        <ReportBadge result={report.result} />
      </p>
      {report.problems.map((problem) => (
        <Notice key={problem}>{problem}.</Notice>
      ))}
      <TableFacts report={report}>
        <Fact name="Last changed">{lastChange(data)}</Fact>
      </TableFacts>
      {columns.length > 0 && <Columns columns={columns} />}
    </>
  )
}
