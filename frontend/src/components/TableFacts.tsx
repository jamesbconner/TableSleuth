import clsx from 'clsx'
import type { ReactNode } from 'react'
import type { LibraryTable, TableSource } from '@/api/types'
import { Fact } from '@/components/ui/Fact'
import { formatBytes, formatCount } from '@/utils/format'
import { sourceAddress } from '@/utils/source'

const FORMATS = { iceberg: 'Iceberg', delta: 'Delta' }

interface Props {
  report: LibraryTable['report']
  /** Left out where the page shows the address already. */
  source?: TableSource
  /** Follows the format. */
  note?: ReactNode
  /** More lines, after the size. */
  children?: ReactNode
}

/** What opening a table found out about it. */
export function TableFacts({ report, source, note, children }: Props) {
  return (
    <dl className="card mt-4 divide-y">
      <Fact name="Format">
        {FORMATS[report.format]}
        {report.format_version && `, ${report.format === 'iceberg' ? 'version ' : ''}`}
        {report.format_version}
        {note}
      </Fact>
      {source && (
        <Fact name={source.kind === 'catalog' ? 'In the catalog' : 'Path'}>
          <span className={clsx(source.kind === 'path' && 'font-mono')}>
            {sourceAddress(source)}
          </span>
        </Fact>
      )}
      {source?.kind !== 'path' && report.location && (
        <Fact name="Location">
          <span className="font-mono">{report.location}</span>
        </Fact>
      )}
      {report.result !== 'unreadable' && (
        <>
          <Fact name="Rows">{formatCount(report.rows)}</Fact>
          <Fact name="Data files">{formatCount(report.files)}</Fact>
          <Fact name="Size">{formatBytes(report.bytes)}</Fact>
          {children}
          <Fact name="Last written by">{report.last_writer ?? 'Unknown'}</Fact>
        </>
      )}
      {report.format_version && (
        <Fact name="Features in use">{report.features.join(', ') || 'None'}</Fact>
      )}
    </dl>
  )
}
