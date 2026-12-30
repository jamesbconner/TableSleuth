import type { ReactNode } from 'react'

/** One line of a list of facts, inside a `<dl>`. */
export function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="px-4 py-3 text-sm sm:flex sm:gap-4">
      <dt className="shrink-0 text-gray-600 sm:w-40 dark:text-gray-400">{name}</dt>
      <dd className="min-w-0 break-words text-gray-900 tabular-nums dark:text-gray-100">
        {children}
      </dd>
    </div>
  )
}
