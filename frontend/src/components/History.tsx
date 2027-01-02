import { useId, useState } from 'react'
import type { LibraryTable, Snapshot, TableRef, Task } from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { SaveCsv } from '@/components/SaveCsv'
import { Trends } from '@/components/Trends'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { TextLink } from '@/components/ui/TextLink'
import { VersionDetails } from '@/components/VersionDetails'
import { useReadOlder, useSnapshots, useWholeHistory } from '@/hooks/useInspection'
import { useDetails } from '@/hooks/useSchema'
import { isActive } from '@/hooks/useTasks'
import { compareAddress, deletedText, speedAddress } from '@/utils/compare'
import { formatBytes, formatCount } from '@/utils/format'
import { historyCsv } from '@/utils/tableCsv'

const NOTE = 'mt-1 text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-1 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const NUMBER = 'px-4 py-2.5 text-right tabular-nums whitespace-nowrap'
const HEAD = 'px-4 py-2 font-medium'
const SMALL = 'block text-xs text-gray-600 dark:text-gray-400'

const NO_TOTALS = { not_read: 'Totals not read yet', unavailable: 'Totals no longer available' }

/** The rows, or the stored rows with a note when deletes hide how many are left. Then the deletes. */
function Rows({ snapshot }: { snapshot: Snapshot }) {
  const { rows, stored_rows: stored, deleted_rows: deleted } = snapshot
  return (
    <>
      {formatCount(rows ?? stored)}
      {rows === null && stored !== null && <span className={SMALL}>before deletes</span>}
      {deleted !== null && deleted > 0 && (
        <span className={SMALL}>{deletedText(snapshot)} deleted</span>
      )}
    </>
  )
}

interface RowProps {
  id: number
  snapshot: Snapshot
  refs: TableRef[]
  chosen: boolean
  /** Missing when two others are chosen already. */
  onChoose?: () => void
}

function Row({ id, snapshot, refs, chosen, onChoose }: RowProps) {
  const { totals, in_table: inTable, is_current: isCurrent } = snapshot
  const time = snapshot.committed_at
  const [open, setOpen] = useState(false)
  const details = useId()
  const row = (
    <tr>
      <th scope="row" className="px-4 py-2.5 text-left font-normal">
        <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <time dateTime={time} className="text-gray-900 tabular-nums dark:text-gray-100">
            {new Date(time).toLocaleString()}
          </time>
          {isCurrent && <Badge tone="ocean">Current</Badge>}
          {!inTable && <Badge tone="neutral">Gone from the table</Badge>}
          {refs.map(({ name, kind }) => (
            <Badge key={name} tone="seafoam">
              {kind === 'tag' ? 'Tag' : 'Branch'} {name}
            </Badge>
          ))}
        </span>
        <span className="block font-mono text-xs break-all text-gray-600 dark:text-gray-400">
          {snapshot.snapshot_id}
        </span>
        <span className="mt-0.5 flex flex-wrap items-center gap-x-3 text-xs">
          <button
            type="button"
            aria-expanded={open}
            aria-controls={open ? details : undefined}
            aria-label={`Details of ${snapshot.snapshot_id}`}
            onClick={() => setOpen(!open)}
            className="text-[var(--color-ocean-600)] hover:underline dark:text-[var(--color-ocean-300)]"
          >
            {open ? 'Hide details' : 'Details'}
          </button>
          <TextLink
            to={`/tables/${id}/files?version=${snapshot.snapshot_id}`}
            aria-label={`Files of ${snapshot.snapshot_id}`}
          >
            Files
          </TextLink>
          {inTable && (
            <TextLink
              to={`/tables/${id}/sample?version=${snapshot.snapshot_id}`}
              aria-label={`Sample of ${snapshot.snapshot_id}`}
            >
              Sample
            </TextLink>
          )}
          {snapshot.parent_id && (
            <TextLink
              to={compareAddress(id, snapshot.parent_id, snapshot.snapshot_id)}
              aria-label={`Changes in ${snapshot.snapshot_id}`}
            >
              Changes
            </TextLink>
          )}
          <label className="flex items-center gap-1.5 text-gray-600 dark:text-gray-400">
            <input
              type="checkbox"
              checked={chosen}
              disabled={!onChoose}
              onChange={onChoose}
              aria-label={`Compare ${snapshot.snapshot_id}`}
            />
            Compare
          </label>
        </span>
      </th>
      <td className="px-4 py-2.5 break-words">{snapshot.operation ?? 'Unknown'}</td>
      {totals === 'known' ? (
        <>
          <td className={`${NUMBER} hidden sm:table-cell`}>{formatCount(snapshot.data_files)}</td>
          <td className={`${NUMBER} hidden md:table-cell`}>{formatCount(snapshot.delete_files)}</td>
          <td className={NUMBER}>
            <Rows snapshot={snapshot} />
          </td>
          <td className={`${NUMBER} hidden sm:table-cell`}>{formatBytes(snapshot.bytes)}</td>
        </>
      ) : (
        <td colSpan={4} className="px-4 py-2.5 text-right text-gray-600 dark:text-gray-400">
          {NO_TOTALS[totals]}
        </td>
      )}
    </tr>
  )
  return (
    <>
      {row}
      {open && (
        <tr id={details}>
          <td colSpan={6} className="bg-gray-50 px-4 py-3 dark:bg-gray-800/40">
            <VersionDetails id={id} version={snapshot.snapshot_id} />
          </td>
        </tr>
      )}
    </>
  )
}

interface SnapshotTableProps {
  id: number
  snapshots: Snapshot[]
  names: 'versions' | 'snapshots'
}

function SnapshotTable({ id, snapshots, names }: SnapshotTableProps) {
  const { data: details } = useDetails(id)
  const [chosen, setChosen] = useState<string[]>([])
  // As in the list, which has the newest first.
  const [after, before] = snapshots
    .map((each) => each.snapshot_id)
    .filter((each) => chosen.includes(each))

  function toggle(snapshot: string) {
    setChosen((now) =>
      now.includes(snapshot) ? now.filter((each) => each !== snapshot) : [...now, snapshot],
    )
  }

  return (
    <>
      {chosen.length > 0 && (
        <p
          role="status"
          className="card sticky top-2 z-10 mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-sm text-gray-700 dark:text-gray-300"
        >
          {before ? (
            <>
              <TextLink to={compareAddress(id, before, after)}>
                Compare the two chosen {names}
              </TextLink>
              <TextLink to={speedAddress(id, before, after)}>Test their speed</TextLink>
            </>
          ) : (
            `Choose another ${names.slice(0, -1)} to compare with.`
          )}
          <Button variant="quiet" onClick={() => setChosen([])}>
            Clear
          </Button>
        </p>
      )}
      <table className="card mt-3 w-full text-sm text-gray-700 dark:text-gray-300">
        <thead className="border-b text-xs text-gray-600 dark:text-gray-400">
          <tr>
            <th className={`${HEAD} text-left`}>Written</th>
            <th className={`${HEAD} text-left`}>Operation</th>
            <th className={`${HEAD} hidden text-right sm:table-cell`}>Data files</th>
            <th className={`${HEAD} hidden text-right md:table-cell`}>Deletes</th>
            <th className={`${HEAD} text-right`}>Rows</th>
            <th className={`${HEAD} hidden text-right sm:table-cell`}>Size</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {snapshots.map((snapshot) => (
            <Row
              key={snapshot.snapshot_id}
              id={id}
              snapshot={snapshot}
              refs={(details?.refs ?? []).filter((ref) => ref.snapshot_id === snapshot.snapshot_id)}
              chosen={chosen.includes(snapshot.snapshot_id)}
              onChoose={
                chosen.length < 2 || chosen.includes(snapshot.snapshot_id)
                  ? () => toggle(snapshot.snapshot_id)
                  : undefined
              }
            />
          ))}
        </tbody>
      </table>
    </>
  )
}

function OlderVersions({ id, unread, task }: { id: number; unread: number; task?: Task }) {
  const read = useReadOlder(id)
  if (task && isActive(task)) return <RunningTask task={task} label="Progress of older versions" />
  if (unread === 0) return null
  return (
    <div className="mt-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-gray-600 dark:text-gray-400">
        <p>
          {formatCount(unread)} older {unread === 1 ? 'version has' : 'versions have'} no totals
          yet.
        </p>
        <Button variant="quiet" disabled={read.isPending} onClick={() => read.mutate()}>
          Read the totals of {unread > 100 ? 'the next 100' : unread === 1 ? 'this one' : 'these'}
        </Button>
      </div>
      {task?.status === 'failed' && !read.error && (
        <p className={ERROR}>Older versions could not be read: {task.progress_message}.</p>
      )}
      {read.error && (
        <p role="alert" className={ERROR}>
          This could not be started: {read.error.message}.
        </p>
      )}
    </div>
  )
}

function ShowMore({ history, left }: { history: ReturnType<typeof useSnapshots>; left: number }) {
  if (!history.hasNextPage) return null
  return (
    <div className="mt-3 text-center">
      <Button
        variant="quiet"
        disabled={history.isFetchingNextPage}
        onClick={() => void history.fetchNextPage()}
      >
        {history.isFetchingNextPage ? 'Loading…' : `Show more (${formatCount(left)} left)`}
      </Button>
    </div>
  )
}

interface Props {
  table: LibraryTable
  /** The newest reading of older versions. */
  older: Task | undefined
  inspecting: boolean
}

/** Every snapshot that inspections have found, newest first. */
export function History({ table, older, inspecting }: Props) {
  const history = useSnapshots(table.id)
  const readAll = useWholeHistory(table.id)
  const { data, error } = history
  const snapshots = data?.pages.flatMap((page) => page.snapshots) ?? []
  const first = data?.pages[0]
  const names = table.report.format === 'delta' ? 'versions' : 'snapshots'

  return (
    <section className="mt-6" aria-labelledby="history">
      <h2 id="history" className="text-sm font-medium text-gray-900 dark:text-gray-100">
        History
      </h2>
      {error && (
        <p role="alert" className={ERROR}>
          The history could not be loaded ({error.message}).
        </p>
      )}
      {!data && !error && <p className={NOTE}>Loading…</p>}
      {first?.total === 0 && (
        <p className={NOTE}>
          {inspecting
            ? `Looking for ${names}…`
            : `No ${names} yet. Inspect the table to find them.`}
        </p>
      )}
      {first && first.total > 0 && (
        <>
          <div className="mt-1 flex flex-wrap items-center gap-x-2">
            <p className="text-sm text-gray-600 dark:text-gray-400">
              {formatCount(first.total)} {first.total === 1 ? names.slice(0, -1) : names}
            </p>
            <SaveCsv
              name={`${table.name}-history`}
              text={async () => {
                const { snapshots: all, refs } = await readAll()
                return historyCsv(table.name, all, refs)
              }}
            />
          </div>
          <OlderVersions id={table.id} unread={first.unread} task={older} />
          <Trends id={table.id} names={names} />
          <SnapshotTable id={table.id} snapshots={snapshots} names={names} />
          <ShowMore history={history} left={first.total - snapshots.length} />
        </>
      )}
    </section>
  )
}
