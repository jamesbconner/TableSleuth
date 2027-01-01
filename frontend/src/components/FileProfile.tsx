import type { ParquetFile } from '@/api/types'
import { ProfileColumns } from '@/components/ProfileColumns'
import { useFileProfiles } from '@/hooks/useProfile'
import type { Owner } from '@/utils/parquetLink'

const NOTE = 'mt-1 text-sm text-gray-600 dark:text-gray-400'

/** What is in the columns of a Parquet file. */
export function FileProfile({ file, owner }: { file: ParquetFile; owner: Owner }) {
  const { task, found, start } = useFileProfiles(file.path, owner)
  const { data, error } = found
  return (
    <section className="mt-6" aria-labelledby="profile">
      <h2 id="profile" className="text-sm font-medium text-gray-900 dark:text-gray-100">
        Profile
      </h2>
      <p className={NOTE}>
        Reads the columns that you choose in full, as they are stored. Profiles are kept for a week.
      </p>
      {error && !data && (
        <p role="alert" className={NOTE}>
          The profiles could not be loaded ({error.message}).
        </p>
      )}
      <ProfileColumns
        columns={file.names.map((name) => ({ name }))}
        profiles={data?.profiles ?? []}
        task={task}
        start={start}
        place={file.path}
        download={file.path.startsWith('s3') ? file.bytes : null}
      />
    </section>
  )
}
