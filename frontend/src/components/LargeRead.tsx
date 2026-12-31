import { Button } from '@/components/ui/Button'
import type { Download } from '@/utils/download'
import { formatBytes } from '@/utils/format'

interface Props {
  download: Download
  note: string
  onDone: (go: boolean) => void
}

/** Asks before a download that can take long and cost something. */
export function LargeRead({ download, note, onDone }: Props) {
  return (
    <div className="card mt-3 flex flex-wrap items-center gap-2 px-4 py-3 text-sm">
      <p className="flex-1 basis-64 text-gray-900 dark:text-gray-100">
        {typeof download === 'number'
          ? `This reads up to ${formatBytes(download)}`
          : 'This reads a table of unknown size'}{' '}
        from S3. {note} AWS charges for data that leaves its region.
      </p>
      <Button autoFocus onClick={() => onDone(true)}>
        Read it
      </Button>
      <Button variant="quiet" onClick={() => onDone(false)}>
        Don’t read
      </Button>
    </div>
  )
}
