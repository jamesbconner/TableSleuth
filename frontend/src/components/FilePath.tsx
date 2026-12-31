import type { LibraryTable, SnapshotFile } from '@/api/types'
import { TextLink } from '@/components/ui/TextLink'
import { shortPath } from '@/utils/files'
import { parquetLink } from '@/utils/parquetLink'

/** Where a file is, with a link to the file itself if it can be opened. */
export function FilePath({ file, table }: { file: SnapshotFile; table: LibraryTable }) {
  if (!file.path) return 'In the table’s log'
  const text = shortPath(file.path, table.report.location)
  if (!file.address) return text
  return <TextLink to={parquetLink(file.address, { table: `${table.id}` })}>{text}</TextLink>
}
