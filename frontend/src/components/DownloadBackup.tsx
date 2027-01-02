import { ButtonLink } from '@/components/ui/Button'

/** Downloads the database and the settings. The browser does it, because the file can be large. */
export function DownloadBackup() {
  return (
    <section className="mt-8" aria-labelledby="backup">
      <h2
        id="backup"
        className="scroll-mt-20 text-lg font-semibold text-gray-900 dark:text-gray-100"
      >
        Backup
      </h2>
      <div className="card mt-4 flex flex-wrap items-center gap-x-4 gap-y-3 px-4 py-3">
        <p className="flex-1 basis-64 text-sm text-gray-700 dark:text-gray-300">
          One file with your library, history, findings and settings. Passwords, keys and catalog
          logins are left out, and the README in it says which. It names your tables and columns, so
          share it with care.
        </p>
        <ButtonLink to="/api/backup" reloadDocument>
          Download
        </ButtonLink>
      </div>
    </section>
  )
}
