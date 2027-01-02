import type { FilesOfSnapshot, LibraryTable, Task } from '@/api/types'
import { OfVersion } from '@/components/OfVersion'
import { SampleRows } from '@/components/SampleRows'
import { useSampleTable } from '@/hooks/useSample'
import { useVersionSchema } from '@/hooks/useSchema'

interface Props {
  table: LibraryTable
  /** The newest task that read rows of a version. */
  sampling: (snapshotId: string) => Task | undefined
  inspecting: boolean
}

function Rows({
  table,
  sampling,
  snapshot,
}: Omit<Props, 'inspecting'> & { snapshot: FilesOfSnapshot['snapshot'] }) {
  const { snapshot_id: version } = snapshot
  const start = useSampleTable(table.id, version)
  const { data: schema } = useVersionSchema(table.id, version)
  const names = schema?.columns?.filter(({ nested }) => !nested).map(({ path }) => path)
  if (!snapshot.in_table) {
    return (
      <p className="mt-3 text-sm text-gray-600 dark:text-gray-400">
        The table no longer has this version, so its rows can’t be read.
      </p>
    )
  }
  return (
    <SampleRows task={sampling(version)} start={start} names={names}>
      Rows in no particular order, without deleted ones. They are kept for an hour.
    </SampleRows>
  )
}

/** A few rows of the version that the address names. */
export function Sample({ table, sampling, inspecting }: Props) {
  return (
    <OfVersion table={table} inspecting={inspecting} title="Sample">
      {(snapshot) => <Rows table={table} sampling={sampling} snapshot={snapshot} />}
    </OfVersion>
  )
}
