import { Fragment, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import type { FilesOfSnapshot, LibraryTable } from '@/api/types'
import { VersionHead } from '@/components/VersionHead'
import { TextLink } from '@/components/ui/TextLink'
import { useFiles } from '@/hooks/useFiles'

const NOTE = 'mt-3 text-sm text-gray-600 dark:text-gray-400'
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
  return (
    <section className="mt-6" aria-labelledby="of-version">
      <VersionHead
        table={table}
        title={title}
        named={named}
        snapshot={error ? undefined : found?.snapshot}
        link={(version) => (
          <TextLink to={`/tables/${table.id}/files?version=${version}`}>Its files</TextLink>
        )}
      />
      {error && (
        <p className={NOTE} role="alert">
          {inspecting ? 'Waiting for the inspection…' : `${error.message}.`}
        </p>
      )}
      {!error && !found && <p className={NOTE}>Loading…</p>}
      {!error && found && (
        <Fragment key={found.snapshot.snapshot_id}>{children(found.snapshot)}</Fragment>
      )}
    </section>
  )
}
