import clsx from 'clsx'
import { useSearchParams } from 'react-router'
import type {
  ChangedFile,
  ChangeGroup,
  FileComparison,
  LibraryTable,
  Snapshot,
  TableComparison,
  Task,
} from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { FilePath } from '@/components/FilePath'
import { CompareRows } from '@/components/CompareRows'
import { SchemaChanges } from '@/components/SchemaChanges'
import { TwoVersions } from '@/components/TwoVersions'
import { Badge, type Tone } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { TextLink } from '@/components/ui/TextLink'
import { CHANGES_PAGE, useComparison, usePrepareComparison } from '@/hooks/useComparison'
import { isActive } from '@/hooks/useTasks'
import { deletedText, speedAddress } from '@/utils/compare'
import { KINDS, kindName, shortPath } from '@/utils/files'
import { formatBytes, formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'
const NUMBER = 'px-4 py-2.5 text-right tabular-nums whitespace-nowrap align-top'
const HEAD = 'px-4 py-2 font-medium'

const CHANGES: { change: ChangeGroup['change']; label: string; tone: Tone }[] = [
  { change: 'added', label: 'Added', tone: 'seafoam' },
  { change: 'removed', label: 'Removed', tone: 'ember' },
  { change: 'deletes changed', label: 'Deletes changed', tone: 'ocean' },
]

type Total = 'data_files' | 'delete_files' | 'stored_rows' | 'rows' | 'bytes'

const TOTALS: [name: string, total: Total, format: (value: number | null) => string][] = [
  ['Data files', 'data_files', formatCount],
  ['Deletes', 'delete_files', formatCount],
  ['Rows in the files', 'stored_rows', formatCount],
  ['Rows after deletes', 'rows', formatCount],
  ['Size', 'bytes', formatBytes],
]

function difference(
  before: number | null,
  after: number | null,
  format: (value: number) => string,
): string {
  if (before === null || after === null) return 'Unknown'
  if (before === after) return 'Same'
  return `${after > before ? '+' : '−'}${format(Math.abs(after - before))}`
}

/** Without a number where one of the two is only the most that it can be. */
function deletedDifference(before: Snapshot, after: Snapshot): string {
  const known = [before, after].every((each) => each.rows !== null || each.deleted_rows === 0)
  const [first, second] = known ? [before.deleted_rows, after.deleted_rows] : [null, null]
  return difference(first, second, formatCount)
}

function Totals({ before, after }: { before: Snapshot; after: Snapshot }) {
  return (
    <table className="card mt-4 w-full text-sm text-gray-700 dark:text-gray-300">
      <thead className="border-b text-right text-xs text-gray-600 dark:text-gray-400">
        <tr>
          <th className={`${HEAD} text-left`}>Total</th>
          <th className={`${HEAD} hidden sm:table-cell`}>Before</th>
          <th className={HEAD}>After</th>
          <th className={HEAD}>Difference</th>
        </tr>
      </thead>
      <tbody className="divide-y">
        {TOTALS.map(([name, total, format]) => (
          <tr key={total}>
            <th scope="row" className="px-4 py-2.5 text-left font-normal">
              {name}
            </th>
            <td className={`${NUMBER} hidden sm:table-cell`}>{format(before[total])}</td>
            <td className={NUMBER}>{format(after[total])}</td>
            <td className={`${NUMBER} text-gray-900 dark:text-gray-100`}>
              {difference(before[total], after[total], format)}
            </td>
          </tr>
        ))}
        <tr>
          <th scope="row" className="px-4 py-2.5 text-left font-normal">
            Deleted rows
          </th>
          <td className={`${NUMBER} hidden sm:table-cell`}>{deletedText(before)}</td>
          <td className={NUMBER}>{deletedText(after)}</td>
          <td className={`${NUMBER} text-gray-900 dark:text-gray-100`}>
            {deletedDifference(before, after)}
          </td>
        </tr>
      </tbody>
    </table>
  )
}

/** What one kind of change adds up to, as a button that shows only its files. */
function Group({
  label,
  groups,
  pressed,
  onPress,
}: {
  label: string
  groups: ChangeGroup[]
  pressed: boolean
  onPress: () => void
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      onClick={onPress}
      className={clsx(
        'card min-w-0 flex-1 basis-44 px-4 py-3 text-left text-sm',
        pressed && 'outline-2 outline-[var(--color-ocean-500)]',
      )}
    >
      <span className="font-medium text-gray-900 dark:text-gray-100">{label}</span>
      {groups.map((group) => (
        <span key={group.content} className="mt-1 block text-gray-700 dark:text-gray-300">
          {kindName(group.content, group.files)}
          {group.change !== 'deletes changed' && (
            <span className="block text-xs text-gray-600 dark:text-gray-400">
              {formatCount(group.rows)} {group.content === 'data' ? 'rows' : 'deletes'},{' '}
              {formatBytes(group.bytes)}
            </span>
          )}
        </span>
      ))}
    </button>
  )
}

function FileRow({ file, table }: { file: ChangedFile; table: LibraryTable }) {
  const { location } = table.report
  const change = CHANGES.find((each) => each.change === file.change)
  return (
    <tr>
      <td className="px-4 py-2.5 align-top">
        <span className="flex flex-wrap items-center gap-2">
          <Badge tone={change?.tone ?? 'neutral'}>{change?.label}</Badge>
          {file.content !== 'data' && <Badge tone="neutral">{KINDS[file.content][0]}</Badge>}
        </span>
        <span className="mt-1 block font-mono text-xs break-all text-gray-900 dark:text-gray-100">
          <FilePath file={file} table={table} />
        </span>
        {file.applies_to && (
          <span className="block text-xs break-all text-gray-600 dark:text-gray-400">
            for {shortPath(file.applies_to, location)}
          </span>
        )}
      </td>
      <td className={NUMBER}>
        {formatCount(file.rows)}
        {file.change === 'deletes changed' && (
          <span className="block text-xs text-gray-600 dark:text-gray-400">
            {formatCount(file.deleted_before)} → {formatCount(file.deleted_after)} deleted
          </span>
        )}
      </td>
      <td className={NUMBER}>{formatBytes(file.bytes)}</td>
    </tr>
  )
}

interface FilesProps {
  found: FileComparison
  table: LibraryTable
  change: string
  page: number
  go: (change: string, page: number) => void
}

function ChangedFiles({ found, table, change, page, go }: FilesProps) {
  const pages = Math.ceil(found.total / CHANGES_PAGE)
  const present = CHANGES.map((each) => ({
    ...each,
    groups: found.groups.filter((group) => group.change === each.change),
  })).filter((each) => each.groups.length > 0)
  if (present.length === 0) {
    return <p className={`mt-1 ${NOTE}`}>Both versions have the same files.</p>
  }
  return (
    <>
      <div className="mt-3 flex flex-wrap gap-3">
        {present.map(({ change: each, label, groups }) => (
          <Group
            key={each}
            label={label}
            groups={groups}
            pressed={change === each}
            onPress={() => go(change === each ? '' : each, 1)}
          />
        ))}
      </div>
      <p className={`mt-3 ${NOTE}`} role="status">
        {change ? `Showing ${formatCount(found.total)} of the changes. ` : ''}
        {formatCount(found.unchanged)} {found.unchanged === 1 ? 'other is' : 'others are'} the same
        in both.
      </p>
      <table className="card mt-3 w-full text-sm text-gray-700 dark:text-gray-300">
        <thead className="border-b text-xs text-gray-600 dark:text-gray-400">
          <tr>
            <th className={`${HEAD} text-left`}>File</th>
            <th className={`${HEAD} text-right`}>Rows</th>
            <th className={`${HEAD} text-right`}>Size</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {found.files.map((file, index) => (
            // Several deletion vectors can be in one file.
            <FileRow key={`${file.change} ${file.path} ${index}`} file={file} table={table} />
          ))}
        </tbody>
      </table>
      {pages > 1 && (
        <nav aria-label="Pages" className={`mt-3 flex items-center justify-center gap-3 ${NOTE}`}>
          <Button variant="quiet" disabled={page <= 1} onClick={() => go(change, page - 1)}>
            Previous
          </Button>
          <span>
            Page {formatCount(page)} of {formatCount(pages)}
          </span>
          <Button variant="quiet" disabled={page >= pages} onClick={() => go(change, page + 1)}>
            Next
          </Button>
        </nav>
      )}
    </>
  )
}

interface NotListedProps {
  id: number
  data: TableComparison
  listing: (snapshotId: string) => Task | undefined
}

/** Offers to read the lists that are missing, or says why the files can't be compared. */
function NotListed({ id, data, listing }: NotListedProps) {
  const { before, after, not_listed: missing } = data
  const prepare = usePrepareComparison(id, before.snapshot_id, after.snapshot_id)
  const tasks = missing.map(listing).filter((task) => task !== undefined)
  const active = tasks.filter(isActive)
  const failed = tasks.find((task) => task.status === 'failed')
  const gone = [before, after].some(
    (each) =>
      missing.includes(each.snapshot_id) && (!each.in_table || each.totals === 'unavailable'),
  )
  if (active.length > 0) {
    return active.map((task) => (
      <RunningTask key={task.id} task={task} label="Progress of the file list" />
    ))
  }
  if (gone) {
    return (
      <p className={`mt-1 ${NOTE}`}>
        The files can’t be compared, because those of one version were not listed while the table
        still had it.
      </p>
    )
  }
  return (
    <>
      <p className={`mt-1 ${NOTE}`}>
        To compare the files, those of {missing.length > 1 ? 'both versions' : 'one version'} have
        to be listed first.
      </p>
      <Button className="mt-3" disabled={prepare.isPending} onClick={() => prepare.mutate()}>
        Compare the files
      </Button>
      {failed && !prepare.error && (
        <p className={ERROR}>The files could not be listed: {failed.progress_message}.</p>
      )}
      {prepare.error && (
        <p role="alert" className={ERROR}>
          This could not be started: {prepare.error.message}.
        </p>
      )}
    </>
  )
}

function SchemaPart({ changes }: { changes: TableComparison['schema_changes'] }) {
  if (changes === null) {
    return <p className={`mt-1 ${NOTE}`}>The schema of one of these versions isn’t known.</p>
  }
  if (changes.length === 0) return <p className={`mt-1 ${NOTE}`}>Both have the same schema.</p>
  return (
    <div className="card mt-3 px-4 py-3 text-sm text-gray-700 dark:text-gray-300">
      <SchemaChanges changes={changes} />
    </div>
  )
}

interface Props {
  table: LibraryTable
  /** The newest listing of a version's files. */
  listing: (snapshotId: string) => Task | undefined
  /** The newest task that compared the rows of two versions. */
  comparing: (before: string, after: string) => Task | undefined
}

/** What is different between two versions. Both are in the address, to be bookmarked. */
export function Compare({ table, listing, comparing }: Props) {
  const [params, setParams] = useSearchParams()
  const [before, after] = [params.get('before') ?? '', params.get('after') ?? '']
  const change = params.get('change') ?? ''
  const page = Math.max(1, Math.floor(Number(params.get('page'))) || 1)
  const { data, error } = useComparison(table.id, before, after, change, page)
  const history = <TextLink to={`/tables/${table.id}/history`}>Choose two in the history</TextLink>

  function go(change: string, page: number) {
    const next = new URLSearchParams({ before, after })
    if (change) next.set('change', change)
    if (page > 1) next.set('page', `${page}`)
    setParams(next, { replace: true })
  }

  if (!before || !after) return <p className={`mt-6 ${NOTE}`}>{history} to compare them.</p>
  if (error) {
    return (
      <p role="alert" className={`mt-6 ${NOTE}`}>
        These can’t be compared: {error.message}. {history}.
      </p>
    )
  }
  if (!data) return <p className={`mt-6 ${NOTE}`}>Loading…</p>
  return (
    <>
      <section className="mt-6" aria-labelledby="compare">
        <h2 id="compare" className={HEADING}>
          What changed
        </h2>
        <TwoVersions id={table.id} before={data.before} after={data.after} />
        <p className={`mt-3 ${NOTE}`}>
          <TextLink to={speedAddress(table.id, before, after)}>
            Test which is faster to read
          </TextLink>
        </p>
        <Totals before={data.before} after={data.after} />
      </section>
      <section className="mt-6" aria-labelledby="schema">
        <h2 id="schema" className={HEADING}>
          Schema
        </h2>
        <SchemaPart changes={data.schema_changes} />
      </section>
      <section className="mt-6" aria-labelledby="changed-rows">
        <h2 id="changed-rows" className={HEADING}>
          Rows
        </h2>
        <CompareRows
          key={`${data.before.snapshot_id} ${data.after.snapshot_id}`}
          table={table}
          comparison={data}
          task={comparing(data.before.snapshot_id, data.after.snapshot_id)}
        />
      </section>
      <section className="mt-6" aria-labelledby="changed-files">
        <h2 id="changed-files" className={HEADING}>
          Files
        </h2>
        {data.files ? (
          <ChangedFiles found={data.files} table={table} change={change} page={page} go={go} />
        ) : (
          <NotListed id={table.id} data={data} listing={listing} />
        )}
      </section>
    </>
  )
}
