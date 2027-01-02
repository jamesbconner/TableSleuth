import type { TableDetails, TableRef, TableUpkeep } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Fact } from '@/components/ui/Fact'
import { TextLink } from '@/components/ui/TextLink'
import { useDetails } from '@/hooks/useSchema'
import { formatBytes, formatCount, formatDuration } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'

function retention(ref: TableRef): string {
  const { max_age_ms: age, min_snapshots: count, max_snapshot_age_ms: snapshotAge } = ref
  const parts = []
  if (age !== null) parts.push(`Kept for ${formatDuration(age)}`)
  if (count !== null) {
    parts.push(`Keeps at least ${formatCount(count)} ${count === 1 ? 'snapshot' : 'snapshots'}`)
  }
  if (snapshotAge !== null) parts.push(`Keeps snapshots for ${formatDuration(snapshotAge)}`)
  return parts.join('. ')
}

function Refs({ id, refs }: { id: number; refs: TableRef[] }) {
  return (
    <section className="mt-6" aria-labelledby="refs">
      <h2 id="refs" className={HEADING}>
        Branches and tags
      </h2>
      <p className={`mt-1 ${NOTE}`}>Each one keeps its snapshot and the files of that snapshot.</p>
      <ul className="card mt-3 divide-y">
        {refs.map((ref) => (
          <li key={ref.name} className="px-4 py-3 text-sm">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="min-w-0 font-medium break-all text-gray-900 dark:text-gray-100">
                {ref.name}
              </span>
              <Badge tone="neutral">{ref.kind === 'tag' ? 'Tag' : 'Branch'}</Badge>
              <TextLink
                to={`/tables/${id}/files?version=${ref.snapshot_id}`}
                className="font-mono text-xs break-all"
              >
                {ref.snapshot_id}
              </TextLink>
            </p>
            {retention(ref) && <p className={`mt-0.5 ${NOTE}`}>{retention(ref)}.</p>}
          </li>
        ))}
      </ul>
    </section>
  )
}

function Layout({ id, details }: { id: number; details: TableDetails }) {
  const { partitioned_by: partitions, sorted_by: order, properties, statistics } = details
  return (
    <section className="mt-6" aria-labelledby="layout">
      <h2 id="layout" className={HEADING}>
        Layout and properties
      </h2>
      <dl className="card mt-3 divide-y">
        <Fact name="Partitioned by">{partitions.join(', ') || 'Nothing'}</Fact>
        {order.length > 0 && <Fact name="Sorted by">{order.join(', ')}</Fact>}
        {statistics && (
          <Fact name="Statistics files">
            {statistics.length === 0 && 'None. Some engines use them to plan joins'}
            {statistics.map(({ kind, snapshot_id: snapshot, bytes }) => (
              <div key={`${kind} ${snapshot}`}>
                {kind === 'columns' ? 'Columns' : 'Partitions'} of{' '}
                <TextLink
                  to={`/tables/${id}/files?version=${snapshot}`}
                  className="font-mono text-xs break-all"
                >
                  {snapshot}
                </TextLink>
                , {formatBytes(bytes)}
              </div>
            ))}
          </Fact>
        )}
      </dl>
      {Object.keys(properties).length > 0 && (
        <dl className="card mt-3 divide-y">
          {Object.entries(properties).map(([name, value]) => (
            <div key={name} className="px-4 py-2 text-xs">
              <dt className="font-mono break-all text-gray-600 dark:text-gray-400">{name}</dt>
              <dd className="font-mono break-all text-gray-900 dark:text-gray-100">{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  )
}

/** What the next clean-up would do about old files. */
function whatIsFreed(upkeep: TableUpkeep, cleanup: string): string {
  const { expired_files: files, expired_bytes: bytes, problem } = upkeep
  if (files === null) return `How many of them can be deleted now is unknown. ${problem}.`
  return files
    ? `${cleanup} would delete ${formatCount(files)} of them now, ${formatBytes(bytes)}.`
    : `${cleanup} would delete none of them yet.`
}

/** What is left behind by the changes to a table, also when it is no problem. */
function Upkeep({ upkeep }: { upkeep: TableUpkeep }) {
  const { commits_since_checkpoint: commits, old_files: files, problem } = upkeep
  const isDelta = commits !== null
  const size = `${formatCount(files)}, ${formatBytes(upkeep.old_bytes)}`
  return (
    <section className="mt-6" aria-labelledby="upkeep">
      <h2 id="upkeep" className={HEADING}>
        Left behind by changes
      </h2>
      <p className={`mt-1 ${NOTE}`}>A finding says so when it becomes a problem.</p>
      <dl className="card mt-3 divide-y">
        <Fact name={isDelta ? 'Files of old versions' : 'Files of other snapshots'}>
          {files === null && `Unknown. ${problem}.`}
          {files === 0 &&
            (isDelta ? 'None that the log still names' : 'None that the current one lacks')}
          {!!files &&
            (isDelta
              ? `At least ${size}. ${whatIsFreed(upkeep, 'VACUUM')}`
              : `${size}, which the current one doesn’t need. ${whatIsFreed(upkeep, 'Expiring old snapshots')}`)}
        </Fact>
        {isDelta && (
          <Fact name="Commits since the last checkpoint">
            {formatCount(commits)}
            {commits > 0 && ', which are read one by one to open the table'}
          </Fact>
        )}
      </dl>
    </section>
  )
}

/** What the table says about itself. `inspected` is whether an inspection could have read it. */
export function Details({ id, inspected }: { id: number; inspected: boolean }) {
  const { data: details, error } = useDetails(id)
  if (error) {
    return (
      <p role="alert" className={`mt-6 ${NOTE}`}>
        The table’s properties could not be loaded ({error.message}).
      </p>
    )
  }
  if (details === null && inspected) {
    return (
      <p className={`mt-6 ${NOTE}`}>
        Inspect the table again to see its layout, properties, branches and tags.
      </p>
    )
  }
  if (!details) return null
  return (
    <>
      {details.refs.length > 0 && <Refs id={id} refs={details.refs} />}
      {details.upkeep && <Upkeep upkeep={details.upkeep} />}
      <Layout id={id} details={details} />
    </>
  )
}
