import type { ReactNode } from 'react'
import type { FilesOfSnapshot, LibraryTable, Snapshot } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Select } from '@/components/ui/Select'
import { TextLink } from '@/components/ui/TextLink'
import { useFileSearch } from '@/hooks/useFiles'
import { useVersions } from '@/hooks/useInspection'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'

function describe({ snapshot_id: id, committed_at: time, ...snapshot }: Snapshot): string {
  const state = snapshot.is_current ? ' · Current' : snapshot.in_table ? '' : ' · Gone'
  return `${new Date(time).toLocaleString()} · ${id}${state}`
}

interface ChooserProps {
  table: LibraryTable
  /** The version that is shown, or that the address asks for. */
  version: string
  /** Whether versions that the table no longer has can be chosen. */
  withGone: boolean
  /** Whether there is something to show of the table itself, which an empty version stands for. */
  withTable?: boolean
}

/** Lets the user choose another version. */
export function VersionChooser({ table, version, withGone, withTable = false }: ChooserProps) {
  const { data, error } = useVersions(table.id)
  const { change } = useFileSearch()
  const word = table.report.format === 'delta' ? 'Version' : 'Snapshot'
  if (error && !data) {
    return <p className={NOTE}>Other versions could not be loaded ({error.message}).</p>
  }
  if (!data || data.total === 0) return null
  const { snapshots, total } = data
  const isListed = snapshots.some((each) => each.snapshot_id === version)
  return (
    <div className="flex max-w-full flex-wrap items-center gap-x-3 gap-y-1">
      <label className={`flex max-w-full items-center gap-2 ${NOTE}`}>
        {word}
        <Select
          className="min-w-0 flex-1"
          value={version}
          onChange={(event) => change({ version: event.target.value })}
        >
          {withTable && <option value="">The table now</option>}
          {!isListed && version && <option value={version}>{version}</option>}
          {snapshots.map((each) => (
            <option
              key={each.snapshot_id}
              value={each.snapshot_id}
              disabled={!each.in_table && !withGone}
            >
              {describe(each)}
            </option>
          ))}
        </Select>
      </label>
      {total > snapshots.length && (
        <TextLink to={`/tables/${table.id}/history`} className="text-sm">
          Older ones
        </TextLink>
      )}
    </div>
  )
}

interface Props {
  table: LibraryTable
  /** What is shown of the version, such as "Sample". */
  title: string
  /** As in the address: an id, or "current". */
  named: string
  /** Missing until it is loaded. */
  snapshot: FilesOfSnapshot['snapshot'] | undefined
  /** Whether there can be something to show of versions that the table no longer has. */
  withGone?: boolean
  /** Whether there is something to show of the table itself too. */
  withTable?: boolean
  /** Leads to something else of the same version. */
  link: (version: string) => ReactNode
}

/** Says which version is shown, and lets the user choose another. */
export function VersionHead(props: Props) {
  const { table, title, named, snapshot, withGone = false, withTable, link } = props
  const { data } = useVersions(table.id)
  const current = data?.snapshots.find((each) => each.is_current)?.snapshot_id
  const version = snapshot?.snapshot_id ?? (named === 'current' ? current : named)
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
      <div>
        <h2
          id="of-version"
          className="flex flex-wrap items-center gap-2 text-sm font-medium text-gray-900 dark:text-gray-100"
        >
          {title}
          {version && ` of ${table.report.format === 'delta' ? 'version' : 'snapshot'} ${version}`}
          {snapshot?.is_current && <Badge tone="ocean">Current</Badge>}
          {snapshot && !snapshot.in_table && <Badge tone="neutral">Gone from the table</Badge>}
        </h2>
        {snapshot && (
          <p className={`mt-1 ${NOTE}`}>
            Written {new Date(snapshot.committed_at).toLocaleString()} ·{' '}
            {link(snapshot.snapshot_id)}
          </p>
        )}
      </div>
      {version && (
        <VersionChooser table={table} version={version} withGone={withGone} withTable={withTable} />
      )}
    </div>
  )
}
