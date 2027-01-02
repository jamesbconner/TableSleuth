import type { ParquetFile } from '@/api/types'
import { SampleRows } from '@/components/SampleRows'
import { useSampleFile } from '@/hooks/useSample'
import type { Owner } from '@/utils/parquetLink'

/** A few rows of a Parquet file. */
export function FileSample({ file, owner }: { file: ParquetFile; owner: Owner }) {
  const { path, names } = file
  const { task, start } = useSampleFile(path, owner)
  return (
    <section className="mt-6" aria-labelledby="sample">
      <h2 id="sample" className="text-sm font-medium text-gray-900 dark:text-gray-100">
        Sample
      </h2>
      <SampleRows task={task} start={start} names={names}>
        The first rows as they are stored. If the file is part of a table, the table can have
        deleted some of them. The rows are kept for an hour.
      </SampleRows>
    </section>
  )
}
