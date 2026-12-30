import type { MaintenanceStatus } from '@/api/types'
import { Badge, type Tone } from '@/components/ui/Badge'
import { Fact } from '@/components/ui/Fact'
import { useCatalogs } from '@/hooks/useConnections'
import { useMaintenance } from '@/hooks/useLibrary'

type Job = MaintenanceStatus['jobs'][number]
type Replica = NonNullable<MaintenanceStatus['replicas']>[number]

const NOTE = 'text-gray-600 dark:text-gray-400'
const FAILURE = 'mt-1 text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'

const NAMES: Record<Job['kind'], string> = {
  compaction: 'Compaction',
  snapshots: 'Snapshot expiry',
  files: 'File cleanup',
}

const STATES: Record<Job['state'] | Replica['state'], [Tone, string]> = {
  successful: ['seafoam', 'Successful'],
  failed: ['ember', 'Failed'],
  disabled: ['neutral', 'Turned off'],
  not_yet_run: ['neutral', 'Not run yet'],
  completed: ['seafoam', 'Up to date'],
  pending: ['ocean', 'Copying'],
  unknown: ['neutral', 'Unknown'],
}

const SETTINGS: Record<string, (value: string | number) => string> = {
  targetFileSizeMB: (size) => `Target file size: ${size} MB`,
  strategy: (name) => `Strategy: ${name}`,
  minSnapshotsToKeep: (count) => `Snapshots kept at least: ${count}`,
  maxSnapshotAgeHours: (hours) => `Longest snapshot age: ${hours} hours`,
  unreferencedDays: (days) => `Days until an unused file is set aside: ${days}`,
  nonCurrentDays: (days) => `Days until it is then deleted: ${days}`,
}

const STORAGE_CLASSES: Record<string, string> = {
  STANDARD: 'Standard',
  INTELLIGENT_TIERING: 'Intelligent-Tiering',
}

function State({ state, time }: { state: Job['state'] | Replica['state']; time?: string | null }) {
  const [tone, label] = STATES[state]
  return (
    <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-1">
      <Badge tone={tone}>{label}</Badge>
      {time && <time dateTime={time}>{new Date(time).toLocaleString()}</time>}
    </span>
  )
}

function JobFact({ job }: { job: Job }) {
  const settings = Object.entries(job.settings ?? {}).map(
    ([name, value]) => SETTINGS[name]?.(value) ?? `${name}: ${value}`,
  )
  return (
    <Fact name={NAMES[job.kind]}>
      <State state={job.state} time={job.last_run} />
      {job.failure && <p className={FAILURE}>AWS says: {job.failure}</p>}
      {settings.length > 0 && <p className={`mt-1 ${NOTE}`}>{settings.join(' · ')}</p>}
      {job.kind === 'files' && <p className={NOTE}>Set for the whole table bucket.</p>}
    </Fact>
  )
}

function Status({ status }: { status: MaintenanceStatus }) {
  const { jobs, storage_class: storageClass, replicas, problems } = status
  return (
    <>
      <dl className="card mt-3 divide-y">
        {jobs.map((job) => (
          <JobFact key={job.kind} job={job} />
        ))}
        <Fact name="Storage class">
          {storageClass ? (STORAGE_CLASSES[storageClass] ?? storageClass) : 'Unknown'}
        </Fact>
        <Fact name="Replication">
          {!replicas && 'Unknown'}
          {replicas?.length === 0 && 'None'}
          {replicas?.map(({ bucket, region, state, last_update: time, failure }) => (
            <div key={`${region} ${bucket}`}>
              {bucket} in {region} <State state={state} time={time} />
              {failure && <p className={FAILURE}>AWS says: {failure}</p>}
            </div>
          ))}
        </Fact>
        <Fact name="Orphan files">
          Not available. S3 Tables doesn’t show single files, so TableSleuth can’t look for them.
          That is the job of AWS’s file cleanup.
        </Fact>
      </dl>
      {problems?.map((problem) => (
        <p key={problem} className={`text-sm ${FAILURE}`}>
          {problem}.
        </p>
      ))}
    </>
  )
}

/** What AWS does for a table in S3 Tables. Shows nothing for tables in other catalogs. */
export function Maintenance({ id, catalog }: { id: number; catalog: string }) {
  const { data: catalogs } = useCatalogs()
  const isS3Tables = catalogs?.find(({ name }) => name === catalog)?.kind === 's3tables'
  const { data: status, error, isFetching } = useMaintenance(id, isS3Tables)
  if (!isS3Tables) return null

  return (
    <section className="mt-8" aria-labelledby="maintenance">
      <h2 id="maintenance" className="text-sm font-medium text-gray-900 dark:text-gray-100">
        Maintenance by AWS
      </h2>
      {error && !isFetching && (
        <p role="alert" className={`text-sm ${FAILURE}`}>
          The maintenance status could not be loaded ({error.message}).
        </p>
      )}
      {!status && isFetching && <p className={`mt-1 text-sm ${NOTE}`}>Asking AWS…</p>}
      {status && !error && <Status status={status} />}
    </section>
  )
}
