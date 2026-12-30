import clsx from 'clsx'
import { useHealth } from '@/hooks/useHealth'

const STATES = {
  pending: { label: 'Checking…', dot: 'bg-gray-400' },
  error: { label: 'Not reachable', dot: 'bg-[var(--color-ember-500)]' },
  success: { label: 'Connected', dot: 'bg-[var(--color-seafoam-500)]' },
}

export default function Status() {
  const { status, error } = useHealth()
  const { label, dot } = STATES[status]

  return (
    <>
      <h1 className="text-xl font-semibold text-gray-900 dark:text-gray-100">Status</h1>
      <dl className="card mt-4 px-4 py-3 flex items-center justify-between text-sm">
        <dt className="text-gray-700 dark:text-gray-300">API</dt>
        <dd
          role="status"
          className="flex items-center gap-2 font-medium text-gray-900 dark:text-gray-100"
        >
          <span aria-hidden className={clsx('h-2 w-2 rounded-full', dot)} />
          {label}
        </dd>
      </dl>
      {error && (
        <p className="mt-2 text-sm text-gray-600 dark:text-gray-400">
          The API did not answer ({error.message}). This page checks again every 10 seconds.
        </p>
      )}
    </>
  )
}
