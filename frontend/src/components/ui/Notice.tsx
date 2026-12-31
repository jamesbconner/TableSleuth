import type { ReactNode } from 'react'

/** Something about this page that needs attention. */
export function Notice({ children }: { children: ReactNode }) {
  return (
    <p className="mt-4 rounded bg-[var(--color-ember-50)] px-4 py-2 text-sm text-[var(--color-ember-900)] dark:bg-[var(--color-ember-950)] dark:text-[var(--color-ember-100)]">
      {children}
    </p>
  )
}
