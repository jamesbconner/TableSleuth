import { Connections } from '@/components/Connections'
import { DownloadBackup } from '@/components/DownloadBackup'
import { StatusRow } from '@/components/StatusRow'
import { useSystemStatus } from '@/hooks/useSystemStatus'
import { PageHeading } from '@/components/ui/PageHeading'

const LABELS = { database: 'Database', redis: 'Redis', worker: 'Background worker' }

export default function Status() {
  const { data, error, isPending } = useSystemStatus()
  // After a failed check, what the API last said about the other services is out of date.
  const services = error ? [] : (data?.services ?? [])

  return (
    <>
      <PageHeading title="Status">Status</PageHeading>
      <dl className="card mt-4 divide-y" aria-live="polite">
        {isPending && <StatusRow name="API" state="checking" text="Checking…" />}
        {error && <StatusRow name="API" state="failed" text="Not reachable" />}
        {data && !error && <StatusRow name="API" state="ok" text="Connected" />}
        {services.map(({ name, ok, error: reason }) => (
          <StatusRow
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
        These are checked again every 10 seconds.
      </p>
      {data && !error && <Connections />}
      {services.some(({ name, ok }) => name === 'database' && ok) && <DownloadBackup />}
    </>
  )
}
