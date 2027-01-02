import clsx from 'clsx'
import type { SizeRange } from '@/api/types'
import { formatBytes, formatCount } from '@/utils/format'
import { sizeLabel } from '@/utils/files'

interface Props {
  sizes: SizeRange[]
  /** The sizes that the list is for, as in the address. */
  min: string | null
  max: string | null
  onChoose: (min: string, max: string) => void
}

/** How many files there are of each size. A click lists only those, and another one all again. */
export function FileSizes({ sizes, min, max, onChoose }: Props) {
  const most = Math.max(...sizes.map(({ files }) => files))
  const filtered = !!min || !!max
  return (
    <div role="group" aria-label="Files by size" className="card mt-3 flex items-start gap-1 p-3">
      {sizes.map(({ min_bytes: low, max_bytes: high, files, bytes }) => {
        const [from, to] = [low ? `${low}` : '', high === null ? '' : `${high}`]
        const chosen = filtered && from === (min ?? '') && to === (max ?? '')
        const label = sizeLabel(from, to)
        const total = `${formatCount(files)} ${files === 1 ? 'file' : 'files'}, ${formatBytes(bytes)}`
        return (
          <button
            key={low}
            type="button"
            className="min-w-0 flex-1 rounded px-0.5 py-1 text-center text-xs text-gray-600 enabled:hover:bg-gray-100 dark:text-gray-400 dark:enabled:hover:bg-gray-800"
            aria-pressed={chosen}
            aria-label={`${label}: ${total}`}
            title={total}
            disabled={files === 0 && !chosen}
            onClick={() => (chosen ? onChoose('', '') : onChoose(from, to))}
          >
            <span className="block text-sm text-gray-900 tabular-nums dark:text-gray-100">
              {formatCount(files)}
            </span>
            <span className="mt-1 flex h-12 items-end" aria-hidden>
              <span
                className={clsx(
                  'w-full rounded-t bg-[var(--color-ocean-500)]',
                  filtered && !chosen && 'opacity-40',
                )}
                style={{ height: files ? `max(2px, ${(100 * files) / most}%)` : 0 }}
              />
            </span>
            <span
              className={clsx(
                'block border-t border-gray-300 pt-1 dark:border-gray-700',
                chosen && 'font-medium text-gray-900 dark:text-gray-100',
              )}
            >
              {label}
            </span>
          </button>
        )
      })}
    </div>
  )
}
