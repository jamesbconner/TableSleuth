import clsx from 'clsx'
import { useSystemStatus } from '@/hooks/useSystemStatus'

const LABELS = { database: 'Database', redis: 'Redis', worker: 'Background worker' }

type State = 'checking' | 'ok' | 'failed'

const DOTS: Record<State, string> = {
  checking: 'bg-gray-400',
  ok: 'bg-[var(--color-seafoam-500)]',
  failed: 'bg-[var(--color-ember-500)]',
}

function Row({ name, state, text }: { name: string; state: State; text: string }) {
  return (
    <div className="px-4 py-3 flex items-center justify-between gap-4 text-sm">
      <dt className="text-gray-700 dark:text-gray-300">{name}</dt>
      <dd className="flex items-center gap-2 font-medium text-gray-900 dark:text-gray-100">
        <span aria-hidden className={clsx('h-2 w-2 rounded-full', DOTS[state])} />
        {text}
      </dd>
    </div>
  )
}

export default function Status() {
  const { data, error, isPending } = useSystemStatus()
  // After a failed check, what the API last said about the other services is out of date.
  const services = error ? [] : (data?.services ?? [])

  return (
    <>
      <h1 className="text-xl font-semibold text-gray-900 dark:text-gray-100">Status</h1>
      <dl className="card mt-4 divide-y" aria-live="polite">
        {isPending && <Row name="API" state="checking" text="Checking…" />}
        {error && <Row name="API" state="failed" text="Not reachable" />}
        {data && !error && <Row name="API" state="ok" text="Connected" />}
        {services.map(({ name, ok, error: reason }) => (
          <Row
            key={name}
            name={LABELS[name]}
            state={ok ? 'ok' : 'failed'}
            text={ok ? 'Connected' : (reason ?? 'Not reachable')}
          />
        ))}
      </dl>
      <p className="mt-2 text-sm text-gray-600 dark:text-gray-400">
        {error && `The API did not answer (${error.message}). `}
        {data && !error && `Version ${data.version}. `}
        This page checks again every 10 seconds.
      </p>
    </>
  )
}
