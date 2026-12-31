import type { FilesOfSnapshot, LibraryTable, Task } from '@/api/types'
import { OfVersion } from '@/components/OfVersion'
import { ProfileColumns } from '@/components/ProfileColumns'
import { useTableProfiles } from '@/hooks/useProfile'

const NOTE = 'mt-3 text-sm text-gray-600 dark:text-gray-400'

interface Props {
  table: LibraryTable
  /** The newest task that profiled a version. */
  profiling: (snapshotId: string) => Task | undefined
  inspecting: boolean
}

function Columns({
  table,
  profiling,
  snapshot,
}: Omit<Props, 'inspecting'> & { snapshot: FilesOfSnapshot['snapshot'] }) {
  const { snapshot_id: version, bytes } = snapshot
  const { found, start } = useTableProfiles(table.id, version)
  const { data, error } = found
  if (!snapshot.in_table) {
    return <p className={NOTE}>The table no longer has this version, so it can’t be profiled.</p>
  }
  if (error && !data) {
    return (
      <p role="alert" className={NOTE}>
        The profiles could not be loaded ({error.message}).
      </p>
    )
  }
  if (!data) return <p className={NOTE}>Loading…</p>
  const { source, report } = table
  const place = source.kind === 'path' ? source.path : report.location
  return (
    <>
      <p className={NOTE}>
        Reads the columns that you choose in full, without deleted rows. Profiles are kept for a
        week.
      </p>
      <ProfileColumns
        columns={data.columns}
        profiles={data.profiles}
        task={profiling(version)}
        start={start}
        // How much of it is in which column is not known before reading.
        download={!place || /^s3/i.test(place) ? (bytes ?? 'unknown') : null}
      />
    </>
  )
}

/** What is in the columns of the version that the address names. */
export function Profile({ table, profiling, inspecting }: Props) {
  return (
    <OfVersion table={table} inspecting={inspecting} title="Profile">
      {(snapshot) => <Columns table={table} profiling={profiling} snapshot={snapshot} />}
    </OfVersion>
  )
}
