import clsx from 'clsx'
import { Link } from 'react-router'
import type { ParquetFiles, ParquetFolder } from '@/api/types'
import { Notice } from '@/components/ui/Notice'
import { TextLink } from '@/components/ui/TextLink'
import { formatBytes, formatCount } from '@/utils/format'
import { parquetLink, type Owner } from '@/utils/parquetLink'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'

function counted(count: number, name: string): string {
  return `${formatCount(count)} ${name}${count === 1 ? '' : 's'}`
}

/** Leads from one way to show a folder to the other. */
function Ways({ path, owner, view }: { path: string; owner: Owner; view?: 'folder' }) {
  const ways = [
    { label: 'All files below', way: undefined },
    { label: 'Folder by folder', way: 'folder' as const },
  ]
  return (
    <nav aria-label="Ways to show this folder" className="mt-3 flex gap-5 border-b text-sm">
      {ways.map(({ label, way }) => (
        <Link
          key={label}
          to={parquetLink(path, owner, { view: way })}
          aria-current={way === view ? 'page' : undefined}
          className={clsx(
            '-mb-px border-b-2 px-1 py-2 font-medium',
            way === view
              ? 'border-[var(--color-ocean-500)] text-gray-900 dark:text-gray-100'
              : 'border-transparent text-gray-600 hover:text-gray-900 dark:text-gray-400 dark:hover:text-gray-100',
          )}
        >
          {label}
        </Link>
      ))}
    </nav>
  )
}

function TableNotice({ format }: { format: ParquetFolder['table'] }) {
  if (!format) return null
  return (
    <Notice>
      This looks like the folder of {format === 'delta' ? 'a Delta' : 'an Iceberg'} table. Its files
      can be old or have deleted rows, which only the table knows.{' '}
      <TextLink to="/tables/add">Add the table</TextLink> to see the files of each version.
    </Notice>
  )
}

interface EntriesProps {
  entries: ParquetFolder['entries']
  linkTo: (entry: ParquetFolder['entries'][number]) => string
}

function Entries({ entries, linkTo }: EntriesProps) {
  if (entries.length === 0) return null
  return (
    <table className="card mt-3 w-full text-sm text-gray-700 dark:text-gray-300">
      <thead className="border-b text-xs text-gray-600 dark:text-gray-400">
        <tr>
          <th className="px-4 py-2 text-left font-medium">Name</th>
          <th className="hidden px-4 py-2 text-left font-medium sm:table-cell">Changed</th>
          <th className="px-4 py-2 text-right font-medium">Size</th>
        </tr>
      </thead>
      <tbody className="divide-y">
        {entries.map((entry) => (
          <tr key={entry.name}>
            <th scope="row" className="px-4 py-2.5 text-left font-mono text-xs font-normal">
              <TextLink to={linkTo(entry)} className="break-all">
                {entry.bytes === null ? `${entry.name}/` : entry.name}
              </TextLink>
            </th>
            <td className="hidden px-4 py-2.5 whitespace-nowrap sm:table-cell">
              {entry.changed_at && new Date(entry.changed_at).toLocaleString()}
            </td>
            <td className="px-4 py-2.5 text-right whitespace-nowrap tabular-nums">
              {entry.bytes !== null && formatBytes(entry.bytes)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** What is directly in a folder. */
export function FolderList({ folder, owner }: { folder: ParquetFolder; owner: Owner }) {
  const { entries, folders, files, hidden } = folder
  return (
    <section className="mt-4" aria-label="Folder">
      <TableNotice format={folder.table} />
      <Ways path={folder.path} owner={owner} view="folder" />
      <p className={`mt-3 ${NOTE}`} role="status">
        {counted(folders, 'folder')}, {counted(files, 'file')} with {formatBytes(folder.bytes)}
        {hidden > 0 && `, and ${formatCount(hidden)} not shown whose names start with _ or a dot`}
      </p>
      {folders + files > entries.length && (
        <p className={NOTE}>
          Only the first {formatCount(entries.length)} are shown. Enter the path of another one to
          open it.
        </p>
      )}
      <Entries
        entries={entries}
        linkTo={({ path }) => parquetLink(path, owner, { view: 'folder' })}
      />
    </section>
  )
}

/** All Parquet files in a folder and in the folders in it. */
export function FileList({ found, owner }: { found: ParquetFiles; owner: Owner }) {
  const { entries, others, complete } = found
  return (
    <section className="mt-4" aria-label="Files">
      <TableNotice format={found.table} />
      <Ways path={found.path} owner={owner} />
      <p className={`mt-3 ${NOTE}`} role="status">
        {complete || entries.length === 0 ? '' : 'The first '}
        {counted(entries.length, 'Parquet file')} with {formatBytes(found.bytes)}
        {complete ? ' in this folder and the folders in it' : ''}.
        {others > 0 &&
          ` ${counted(others, 'other file')} ${others === 1 ? 'has a name that doesn’t' : 'have names that don’t'} end in .parquet, .parq or .pq. Go folder by folder to open ${others === 1 ? 'it' : 'them'}.`}
      </p>
      {!complete && (
        <p className={NOTE}>
          This folder is too large to show all of it. Open a folder further down to see the rest.
        </p>
      )}
      <Entries
        entries={entries}
        linkTo={({ path }) => parquetLink(path, owner, { under: found.path })}
      />
    </section>
  )
}
