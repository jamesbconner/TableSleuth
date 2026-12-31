import { useSearchParams } from 'react-router'
import type { FilesOfSnapshot, LibraryTable, Task } from '@/api/types'
import { SampleRows } from '@/components/SampleRows'
import { Badge } from '@/components/ui/Badge'
import { TextLink } from '@/components/ui/TextLink'
import { useFiles } from '@/hooks/useFiles'
import { useSampleTable } from '@/hooks/useSample'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const NO_FILTERS = new URLSearchParams()

interface Props {
  table: LibraryTable
  /** The newest task that read rows of a version. */
  sampling: (snapshotId: string) => Task | undefined
  inspecting: boolean
}

function OfVersion({
  table,
  sampling,
  snapshot,
}: Omit<Props, 'inspecting'> & { snapshot: FilesOfSnapshot['snapshot'] }) {
  const { snapshot_id: version } = snapshot
  const start = useSampleTable(table.id, version)
  return (
    <section className="mt-6" aria-labelledby="sample">
      <h2
        id="sample"
        className="flex flex-wrap items-center gap-2 text-sm font-medium text-gray-900 dark:text-gray-100"
      >
        Sample of {table.report.format === 'delta' ? 'version' : 'snapshot'} {version}
        {snapshot.is_current && <Badge tone="ocean">Current</Badge>}
        {!snapshot.in_table && <Badge tone="neutral">Gone from the table</Badge>}
      </h2>
      <p className={`mt-1 ${NOTE}`}>
        Written {new Date(snapshot.committed_at).toLocaleString()} ·{' '}
        <TextLink to={`/tables/${table.id}/history`}>Choose another</TextLink> ·{' '}
        <TextLink to={`/tables/${table.id}/files?version=${version}`}>Its files</TextLink>
      </p>
      {snapshot.in_table ? (
        <SampleRows task={sampling(version)} start={start}>
          Up to 100 rows, in no particular order and without deleted ones. They are kept for an
          hour.
        </SampleRows>
      ) : (
        <p className={`mt-3 ${NOTE}`}>
          The table no longer has this version, so its rows can’t be read.
        </p>
      )}
    </section>
  )
}

/** A few rows of the version that the address names. */
export function Sample({ table, sampling, inspecting }: Props) {
  const [params] = useSearchParams()
  const version = params.get('version') ?? 'current'
  // For which version this is. The list of files comes along.
  const { data: found, error } = useFiles(table.id, version, NO_FILTERS, 1)
  if (error) {
    return (
      <p className={`mt-6 ${NOTE}`} role="alert">
        {inspecting ? 'Waiting for the inspection…' : `${error.message}.`}
      </p>
    )
  }
  if (!found) return <p className={`mt-6 ${NOTE}`}>Loading…</p>
  const { snapshot } = found
  return (
    <OfVersion key={snapshot.snapshot_id} table={table} sampling={sampling} snapshot={snapshot} />
  )
}
