import { useEffect, useState } from 'react'
import { useLocation } from 'react-router'
import type { FilesOfSnapshot, LibraryTable, SnapshotFile, Task } from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Select } from '@/components/ui/Select'
import { TextLink } from '@/components/ui/TextLink'
import { FILES_PAGE, useFiles, useFileSearch, useListFiles } from '@/hooks/useFiles'
import { isActive } from '@/hooks/useTasks'
import { formatBytes, formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const NUMBER = 'px-4 py-2.5 text-right tabular-nums whitespace-nowrap align-top'

const KINDS: Record<SnapshotFile['content'], [one: string, many: string]> = {
  data: ['data file', 'data files'],
  'position deletes': ['position delete file', 'position delete files'],
  'equality deletes': ['equality delete file', 'equality delete files'],
  'deletion vector': ['deletion vector', 'deletion vectors'],
}

/** Sizes to choose from, as the smallest and the largest number of bytes. */
const SIZES: [label: string, min: string, max: string][] = [
  ['Any size', '', ''],
  ['Under 1 MB', '', '1000000'],
  ['Under 32 MB', '', '32000000'],
  ['Under 128 MB', '', '128000000'],
  ['128 MB or more', '128000000', ''],
  ['512 MB or more', '512000000', ''],
  ['1 GB or more', '1000000000', ''],
]

function kindName(kind: string, count: number): string {
  const names = KINDS[kind as SnapshotFile['content']]
  return `${formatCount(count)} ${names[count === 1 ? 0 : 1]}`
}

/** A path without the table's own folder, which is the same for every file. */
function shortPath(path: string, location: string | null | undefined): string {
  const folder = location ? `${location.replace(/\/$/, '')}/` : ''
  return folder && path.startsWith(folder) ? path.slice(folder.length) : path
}

type Search = ReturnType<typeof useFileSearch>

function SearchBox({ search }: { search: Search }) {
  const inAddress = search.params.get('search') ?? ''
  const [text, setText] = useState(inAddress)
  const { change } = search
  // Waits for a pause in typing, because each change asks the server.
  useEffect(() => {
    const timer = setTimeout(() => text !== inAddress && change({ search: text }), 300)
    return () => clearTimeout(timer)
    // Only typing starts it: the address also changes for other reasons.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])
  return (
    <Input
      type="search"
      aria-label="Filter files"
      placeholder="Filter by path or partition"
      className="min-w-0 flex-1 basis-60"
      maxLength={500}
      value={text}
      onChange={(event) => setText(event.target.value)}
    />
  )
}

function Filters({ search, contents }: { search: Search; contents: Record<string, number> }) {
  const { params, change } = search
  const partition = params.get('partition')
  const size = SIZES.findIndex(
    ([, min, max]) =>
      min === (params.get('min_bytes') ?? '') && max === (params.get('max_bytes') ?? ''),
  )
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      <SearchBox search={search} />
      {Object.keys(contents).length > 1 && (
        <Select
          aria-label="Kind"
          value={params.get('content') ?? ''}
          onChange={(event) => change({ content: event.target.value })}
        >
          <option value="">All kinds</option>
          {Object.entries(contents).map(([kind, count]) => (
            <option key={kind} value={kind}>
              {kindName(kind, count)}
            </option>
          ))}
        </Select>
      )}
      <Select
        aria-label="Size"
        value={size}
        onChange={(event) => {
          const [, min, max] = SIZES[Number(event.target.value)]
          change({ min_bytes: min, max_bytes: max })
        }}
      >
        {size < 0 && <option value={-1}>Other size</option>}
        {SIZES.map(([label], index) => (
          <option key={label} value={index}>
            {label}
          </option>
        ))}
      </Select>
      {partition && (
        <Button variant="quiet" onClick={() => change({ partition: '' })}>
          Partition {partition} ✕<span className="sr-only"> Remove this filter</span>
        </Button>
      )}
    </div>
  )
}

interface HeadProps {
  search: Search
  column: string
  className?: string
  children: string
}

function SortHead({ search, column, className = '', children }: HeadProps) {
  const { params, change } = search
  const sorted = (params.get('sort') ?? 'path') === column
  const descending = params.get('descending') === 'true'
  // Numbers start with the largest, which is what one usually looks for.
  const first = column === 'rows' || column === 'bytes'
  const next = sorted ? !descending : first
  return (
    <th
      className={`px-4 py-2 font-medium ${className}`}
      aria-sort={sorted ? (descending ? 'descending' : 'ascending') : undefined}
    >
      <button
        type="button"
        className="rounded hover:text-gray-900 dark:hover:text-gray-100"
        onClick={() =>
          change({ sort: column === 'path' ? '' : column, descending: next ? 'true' : '' })
        }
      >
        {children}
        <span aria-hidden>{sorted ? (descending ? ' ↓' : ' ↑') : ''}</span>
      </button>
    </th>
  )
}

function Row({ file, table, search }: { file: SnapshotFile; table: LibraryTable; search: Search }) {
  const { content, path, applies_to: appliesTo, partition_label: partition } = file
  const { location } = table.report
  return (
    <tr>
      <td className="px-4 py-2.5 align-top">
        <span
          className="font-mono text-xs break-all text-gray-900 dark:text-gray-100"
          title={path ?? ''}
        >
          {path ? shortPath(path, location) : 'In the table’s log'}
        </span>
        {content !== 'data' && (
          <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
            <Badge tone="neutral">{KINDS[content][0]}</Badge>
            {appliesTo && (
              <span className="break-all text-gray-600 dark:text-gray-400">
                for {shortPath(appliesTo, location)}
              </span>
            )}
          </span>
        )}
      </td>
      <td className="hidden px-4 py-2.5 align-top md:table-cell">
        {partition && (
          <button
            type="button"
            className="rounded text-left break-all text-[var(--color-ocean-600)] hover:underline dark:text-[var(--color-ocean-300)]"
            title="Show only this partition"
            onClick={() => search.change({ partition })}
          >
            {partition}
          </button>
        )}
      </td>
      <td className={NUMBER}>{formatCount(file.rows)}</td>
      <td className={NUMBER}>
        {formatBytes(file.bytes)}
        {file.format === 'PUFFIN' && (
          <span className="block text-xs text-gray-600 dark:text-gray-400">whole file</span>
        )}
      </td>
    </tr>
  )
}

function PageLink({ page, children }: { page: number; children: string }) {
  const { search } = useLocation()
  const params = new URLSearchParams(search)
  if (page > 1) params.set('page', `${page}`)
  else params.delete('page')
  return <TextLink to={{ search: `${params}` }}>{children}</TextLink>
}

function FileTable({
  found,
  table,
  search,
}: {
  found: FilesOfSnapshot
  table: LibraryTable
  search: Search
}) {
  const { page, params } = search
  const pages = Math.ceil(found.total / FILES_PAGE)
  const all = Object.values(found.contents).reduce((sum, count) => sum + count, 0)
  const filtered = ['content', 'partition', 'search', 'min_bytes', 'max_bytes'].some((name) =>
    params.has(name),
  )
  if (all === 0) return <p className={`mt-3 ${NOTE}`}>This version has no files.</p>
  return (
    <>
      <Filters search={search} contents={found.contents} />
      <p className={`mt-3 ${NOTE}`} role="status">
        {filtered
          ? `${formatCount(found.total)} of ${formatCount(all)} match, ${formatBytes(found.bytes)}`
          : `${Object.entries(found.contents)
              .map(([kind, count]) => kindName(kind, count))
              .join(', ')}, ${formatBytes(found.bytes)}`}
      </p>
      {found.files.length > 0 && (
        <table className="card mt-3 w-full text-sm text-gray-700 dark:text-gray-300">
          <thead className="border-b text-xs text-gray-600 dark:text-gray-400">
            <tr>
              <SortHead search={search} column="path" className="text-left">
                File
              </SortHead>
              <SortHead
                search={search}
                column="partition"
                className="hidden text-left md:table-cell"
              >
                Partition
              </SortHead>
              <SortHead search={search} column="rows" className="text-right">
                Rows
              </SortHead>
              <SortHead search={search} column="bytes" className="text-right">
                Size
              </SortHead>
            </tr>
          </thead>
          <tbody className="divide-y">
            {found.files.map((file, index) => (
              // Several deletion vectors can be in one file.
              <Row key={`${file.path} ${index}`} file={file} table={table} search={search} />
            ))}
          </tbody>
        </table>
      )}
      {(pages > 1 || page > 1) && (
        <nav aria-label="Pages" className={`mt-3 flex justify-center gap-4 ${NOTE}`}>
          {page > 1 && <PageLink page={Math.min(page - 1, Math.max(pages, 1))}>Previous</PageLink>}
          <span>
            Page {formatCount(page)} of {formatCount(pages)}
          </span>
          {page < pages && <PageLink page={page + 1}>Next</PageLink>}
        </nav>
      )}
    </>
  )
}

/** Offers to read a list that isn't stored, or says why that can't be done. */
function NotListed({ id, found, task }: { id: number; found: FilesOfSnapshot; task?: Task }) {
  const { snapshot } = found
  const list = useListFiles(id, snapshot.snapshot_id)
  if (task && isActive(task)) return <RunningTask task={task} label="Progress of the file list" />
  if (!snapshot.in_table || snapshot.totals === 'unavailable') {
    return (
      <p className={`mt-3 ${NOTE}`}>
        The files of this version were not listed while the table still had it. Its totals, if
        known, are in the history.
      </p>
    )
  }
  return (
    <div className="mt-3">
      <p className={NOTE}>
        The files of this version are not listed yet. The newest 10 lists of each table are kept.
      </p>
      <Button className="mt-3" disabled={list.isPending} onClick={() => list.mutate()}>
        List the files
      </Button>
      {task?.status === 'failed' && !list.error && (
        <p className={ERROR}>The files could not be listed: {task.progress_message}.</p>
      )}
      {list.error && (
        <p role="alert" className={ERROR}>
          This could not be started: {list.error.message}.
        </p>
      )}
    </div>
  )
}

interface Props {
  table: LibraryTable
  /** The newest listing of a version's files. */
  listing: (snapshotId: string) => Task | undefined
  inspecting: boolean
}

/** The files of one version. */
export function Files({ table, listing, inspecting }: Props) {
  const search = useFileSearch()
  const { version, page, params } = search
  const { data: found, error } = useFiles(table.id, version, params, page)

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
    <section className="mt-6" aria-labelledby="files">
      <h2
        id="files"
        className="flex flex-wrap items-center gap-2 text-sm font-medium text-gray-900 dark:text-gray-100"
      >
        Files of {table.report.format === 'delta' ? 'version' : 'snapshot'} {snapshot.snapshot_id}
        {snapshot.is_current && <Badge tone="ocean">Current</Badge>}
        {!snapshot.in_table && <Badge tone="neutral">Gone from the table</Badge>}
      </h2>
      <p className={`mt-1 ${NOTE}`}>
        Written {new Date(snapshot.committed_at).toLocaleString()} ·{' '}
        <TextLink to={`/tables/${table.id}/history`}>Choose another</TextLink>
      </p>
      {found.stored ? (
        <FileTable found={found} table={table} search={search} />
      ) : (
        <NotListed id={table.id} found={found} task={listing(snapshot.snapshot_id)} />
      )}
    </section>
  )
}
