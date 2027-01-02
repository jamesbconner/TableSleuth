import { DownloadBackup } from '@/components/DownloadBackup'
import { Limits } from '@/components/Limits'
import { PageHeading } from '@/components/ui/PageHeading'

/** What can be changed for the whole application, and a copy of everything in it. */
export default function Settings() {
  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <PageHeading title="Settings">Settings</PageHeading>
        {/* The limits are long, so nobody would see what comes after them. */}
        <a
          href="#backup"
          className="text-sm text-[var(--color-ocean-600)] hover:underline dark:text-[var(--color-ocean-300)]"
        >
          Go to the backup
        </a>
      </div>
      <Limits />
      <DownloadBackup />
    </>
  )
}
