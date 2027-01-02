import type { ReactNode } from 'react'

/** A value with its name in front, for lines where nothing else says what the value is. */
export function Labeled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <span className="min-w-0 break-words">
      <span className="text-gray-500 dark:text-gray-400">{label}:</span> <span>{children}</span>
    </span>
  )
}
