import clsx from 'clsx'
import type { ReactNode } from 'react'

interface Props {
  /** What is always shown. Clicking it shows or hides the rest. */
  summary: ReactNode
  children: ReactNode
  /** A link that works without opening the row. */
  action?: ReactNode
  onOpen?: () => void
}

/** A row that opens when it is clicked. */
export function Foldout({ summary, children, action, onOpen }: Props) {
  const details = (
    <details
      className="group"
      onToggle={(event) => {
        if (event.currentTarget.open) onOpen?.()
      }}
    >
      <summary className="flex cursor-pointer list-none items-start gap-3 px-4 py-3 -outline-offset-2 hover:bg-gray-50 dark:hover:bg-gray-800 [&::-webkit-details-marker]:hidden">
        <svg
          aria-hidden
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          className="mt-0.5 size-4 shrink-0 text-gray-500 group-open:rotate-90 dark:text-gray-400"
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
        </svg>
        <div className={clsx('min-w-0 flex-1', action && 'pr-24')}>{summary}</div>
      </summary>
      <div className="px-4 pb-4">{children}</div>
    </details>
  )
  if (!action) return details
  // Next to the summary and not in it, because that is a button for screen readers.
  return (
    <div className="relative">
      {details}
      <div className="absolute top-3 right-4 text-sm">{action}</div>
    </div>
  )
}
