import type { ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import type { FilesOfSnapshot, LibraryTable } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { TextLink } from '@/components/ui/TextLink'
import { useFiles } from '@/hooks/useFiles'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const NO_FILTERS = new URLSearchParams()

interface Props {
  table: LibraryTable
  inspecting: boolean
  /** What is read of the version, such as "Sample". */
  title: string
  children: (snapshot: FilesOfSnapshot['snapshot']) => ReactNode
}

/** Something that is read from the version that the address names. */
export function OfVersion({ table, inspecting, title, children }: Props) {
  const [params] = useSearchParams()
  // For which version this is. The list of files comes along.
  const named = params.get('version') ?? 'current'
  const { data: found, error } = useFiles(table.id, named, NO_FILTERS, 1)
  if (error) {
    return (
      <p className={`mt-6 ${NOTE}`} role="alert">
        {inspecting ? 'Waiting for the inspection…' : `${error.message}.`}
      </p>
    )
  }
  if (!found) return <p className={`mt-6 ${NOTE}`}>Loading…</p>
  const { snapshot } = found
  const { snapshot_id: version } = snapshot
  return (
    <section key={version} className="mt-6" aria-labelledby="of-version">
      <h2
        id="of-version"
        className="flex flex-wrap items-center gap-2 text-sm font-medium text-gray-900 dark:text-gray-100"
      >
        {title} of {table.report.format === 'delta' ? 'version' : 'snapshot'} {version}
        {snapshot.is_current && <Badge tone="ocean">Current</Badge>}
        {!snapshot.in_table && <Badge tone="neutral">Gone from the table</Badge>}
      </h2>
      <p className={`mt-1 ${NOTE}`}>
        Written {new Date(snapshot.committed_at).toLocaleString()} ·{' '}
        <TextLink to={`/tables/${table.id}/history`}>Choose another</TextLink> ·{' '}
        <TextLink to={`/tables/${table.id}/files?version=${version}`}>Its files</TextLink>
      </p>
      {children(snapshot)}
    </section>
  )
}
