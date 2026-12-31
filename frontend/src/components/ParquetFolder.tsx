import type { ParquetFolder } from '@/api/types'
import { Notice } from '@/components/ui/Notice'
import { TextLink } from '@/components/ui/TextLink'
import { formatBytes, formatCount } from '@/utils/format'
import { parquetLink, type Owner } from '@/utils/parquetLink'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'

function counted(count: number, name: string): string {
  return `${formatCount(count)} ${name}${count === 1 ? '' : 's'}`
}

/** What is directly in a folder. */
export function FolderList({ folder, owner }: { folder: ParquetFolder; owner: Owner }) {
  const { entries, folders, files, hidden } = folder
  return (
    <section className="mt-4" aria-label="Folder">
      {folder.table && (
        <Notice>
          This looks like the folder of {folder.table === 'delta' ? 'a Delta' : 'an Iceberg'} table.
          Its files can be old or have deleted rows, which only the table knows.{' '}
          <TextLink to="/tables/add">Add the table</TextLink> to see the files of each version.
        </Notice>
      )}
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
      {entries.length > 0 && (
        <table className="card mt-3 w-full text-sm text-gray-700 dark:text-gray-300">
          <thead className="border-b text-xs text-gray-600 dark:text-gray-400">
            <tr>
              <th className="px-4 py-2 text-left font-medium">Name</th>
              <th className="hidden px-4 py-2 text-left font-medium sm:table-cell">Changed</th>
              <th className="px-4 py-2 text-right font-medium">Size</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {entries.map(({ name, path, bytes, changed_at: changed }) => (
              <tr key={name}>
                <th scope="row" className="px-4 py-2.5 text-left font-mono text-xs font-normal">
                  <TextLink to={parquetLink(path, owner)} className="break-all">
                    {bytes === null ? `${name}/` : name}
                  </TextLink>
                </th>
                <td className="hidden px-4 py-2.5 whitespace-nowrap sm:table-cell">
                  {changed && new Date(changed).toLocaleString()}
                </td>
                <td className="px-4 py-2.5 text-right whitespace-nowrap tabular-nums">
                  {bytes !== null && formatBytes(bytes)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
