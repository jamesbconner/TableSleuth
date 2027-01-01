import type { UseQueryResult } from '@tanstack/react-query'
import type { AwsStatus, LocalStatus } from '@/api/types'
import { StatusRow } from '@/components/StatusRow'
import { Button } from '@/components/ui/Button'
import type { State } from '@/components/ui/Dot'
import { TextLink } from '@/components/ui/TextLink'
import { catalogLink } from '@/utils/catalogLink'
import { CATALOG_KINDS } from '@/utils/catalogKinds'
import { useConnections } from '@/hooks/useConnections'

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

function showLocal({ data, error, isFetching }: UseQueryResult<LocalStatus>): Shown {
  if (isFetching) return CHECKING
  if (error) return { state: 'failed', text: error.message }
  if (data?.state === 'ok') return { state: 'ok', text: 'Readable' }
  if (data?.state === 'failed') return { state: 'failed', text: data.error ?? 'Not readable' }
  return { state: 'off', text: 'Nothing in it' }
}

function showCatalog(query: UseQueryResult<string[][]> | undefined): Shown {
  if (!query || query.isFetching) return CHECKING
  if (query.error) return { state: 'failed', text: query.error.message }
  const count = query.data?.length ?? 0
  return { state: 'ok', text: `Connected, ${count} ${count === 1 ? 'namespace' : 'namespaces'}` }
}

const NAMESPACE_LIMIT = 10

/** Leads to the tables of each namespace. */
function NamespaceLinks({ catalog, namespaces }: { catalog: string; namespaces: string[][] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1" aria-label={`Namespaces in ${catalog}`}>
      {namespaces.slice(0, NAMESPACE_LIMIT).map((namespace) => (
        <li key={namespace.join('\0')} className="min-w-0 break-words">
          <TextLink to={catalogLink(catalog, namespace)}>{namespace.join('.')}</TextLink>
        </li>
      ))}
      {namespaces.length > NAMESPACE_LIMIT && (
        <li>
          <TextLink to={catalogLink(catalog)}>Show all {namespaces.length}</TextLink>
        </li>
      )}
    </ul>
  )
}

export function Connections() {
  const { aws, local, catalogs, namespaces, isChecking, checkAgain } = useConnections()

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
        <StatusRow name="Local folder" {...showLocal(local)} />
        {catalogs.data?.map(({ name, kind }, index) => (
          <StatusRow
            key={name}
            name={name}
            detail={CATALOG_KINDS[kind]}
            {...showCatalog(namespaces[index])}
          >
            {namespaces[index]?.isSuccess && namespaces[index].data.length > 0 && (
              <NamespaceLinks catalog={name} namespaces={namespaces[index].data} />
            )}
          </StatusRow>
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
