import type { UseQueryResult } from '@tanstack/react-query'
import type { AwsStatus, Catalog } from '@/api/types'
import { StatusRow, type State } from '@/components/StatusRow'
import { Button } from '@/components/ui/Button'
import { useConnections } from '@/hooks/useConnections'

const KINDS: Record<Catalog['kind'], string> = {
  glue: 'AWS Glue',
  s3tables: 'S3 Tables',
  rest: 'REST',
  sqlite: 'SQLite file',
  unsupported: 'Not supported',
}

interface Shown {
  state: State
  text: string
}

const CHECKING: Shown = { state: 'checking', text: 'Checking…' }

function showAws({ data, error, isFetching }: UseQueryResult<AwsStatus>): Shown {
  if (isFetching) return CHECKING
  if (error) return { state: 'failed', text: error.message }
  if (data?.state === 'ok') return { state: 'ok', text: 'Connected' }
  if (data?.state === 'failed') return { state: 'failed', text: data.error ?? 'Not reachable' }
  return { state: 'off', text: 'No credentials' }
}

function showCatalog(query: UseQueryResult<string[][]> | undefined): Shown {
  if (!query || query.isFetching) return CHECKING
  if (query.error) return { state: 'failed', text: query.error.message }
  const count = query.data?.length ?? 0
  return { state: 'ok', text: `Connected, ${count} ${count === 1 ? 'namespace' : 'namespaces'}` }
}

export function Connections() {
  const { aws, catalogs, namespaces, isChecking, checkAgain } = useConnections()

  return (
    <section className="mt-8" aria-labelledby="connections">
      <div className="flex items-center justify-between gap-4">
        <h2 id="connections" className="text-lg font-semibold text-gray-900 dark:text-gray-100">
          Connections
        </h2>
        <Button disabled={isChecking} onClick={() => void checkAgain()}>
          Check again
        </Button>
      </div>
      <dl className="card mt-4 divide-y" aria-live="polite">
        <StatusRow name="AWS" {...showAws(aws)} />
        {catalogs.data?.map(({ name, kind }, index) => (
          <StatusRow
            key={name}
            name={name}
            detail={KINDS[kind]}
            {...showCatalog(namespaces[index])}
          />
        ))}
        {catalogs.error && (
          <StatusRow name="Catalogs" state="failed" text={catalogs.error.message} />
        )}
      </dl>
      {catalogs.data?.length === 0 && (
        <p className="mt-2 text-sm text-gray-600 dark:text-gray-400">
          No catalogs yet. Put your .pyiceberg.yaml file in the config folder, then check again.
        </p>
      )}
    </section>
  )
}
