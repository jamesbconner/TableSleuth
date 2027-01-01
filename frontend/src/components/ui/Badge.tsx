import clsx from 'clsx'
import type { ReactNode } from 'react'

const TONES = {
  neutral: 'bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300',
  ocean:
    'bg-[var(--color-ocean-100)] text-[var(--color-ocean-800)] dark:bg-[var(--color-ocean-900)] dark:text-[var(--color-ocean-200)]',
  seafoam:
    'bg-[var(--color-seafoam-100)] text-[var(--color-seafoam-800)] dark:bg-[var(--color-seafoam-900)] dark:text-[var(--color-seafoam-200)]',
  ember:
    'bg-[var(--color-ember-100)] text-[var(--color-ember-800)] dark:bg-[var(--color-ember-900)] dark:text-[var(--color-ember-200)]',
  strong: 'bg-[var(--color-ember-500)] text-[var(--color-ember-950)]',
  sand: 'bg-[var(--color-sand-100)] text-[var(--color-sand-800)] dark:bg-[var(--color-sand-900)] dark:text-[var(--color-sand-200)]',
}

export type Tone = keyof typeof TONES

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span
      className={clsx('rounded px-2 py-0.5 text-xs font-medium whitespace-nowrap', TONES[tone])}
    >
      {children}
    </span>
  )
}
