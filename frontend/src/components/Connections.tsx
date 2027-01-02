import type { UseQueryResult } from '@tanstack/react-query'
import { useId, type ReactNode } from 'react'
import type { AwsStatus, Catalog, LocalStatus } from '@/api/types'
import { CatalogTitle } from '@/components/CatalogTitle'
import { StatusRow } from '@/components/StatusRow'
import { Button } from '@/components/ui/Button'
import type { State } from '@/components/ui/Dot'
import { TextLink } from '@/components/ui/TextLink'
import { catalogLink } from '@/utils/catalogLink'
import { PLACES } from '@/utils/places'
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
  return { state: 'off', text: 'Not set up' }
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
      <li className="text-gray-500 dark:text-gray-400" aria-hidden>
        Namespaces:
      </li>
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

interface GroupProps {
  title: string
  children: ReactNode
}

function Group({ title, children }: GroupProps) {
  const id = useId()
  return (
    <section className="mt-4" aria-labelledby={id}>
      <h3 id={id} className="text-sm font-medium text-gray-900 dark:text-gray-100">
        {title}
      </h3>
      <dl className="card mt-2 divide-y">{children}</dl>
    </section>
  )
}

interface CatalogRowProps {
  catalog: Catalog
  namespaces: UseQueryResult<string[][]> | undefined
}

function CatalogRow({ catalog, namespaces }: CatalogRowProps) {
  return (
    <StatusRow name={<CatalogTitle {...catalog} />} {...showCatalog(namespaces)}>
      {namespaces?.isSuccess && namespaces.data.length > 0 && (
        <NamespaceLinks catalog={catalog.name} namespaces={namespaces.data} />
      )}
    </StatusRow>
  )
}

/** Every connection, by the place where the tables are. */
export function Connections() {
  const { aws, local, catalogs, namespaces, isChecking, checkAgain } = useConnections()
  // What the catalogs of a place rely on. These places are also shown when they are not set up.
  const first: Partial<Record<string, ReactNode>> = {
    AWS: <StatusRow name="Credentials" {...showAws(aws)} />,
    Local: <StatusRow name="Tables folder" {...showLocal(local)} />,
  }
  const rows = (catalogs.data ?? []).map((catalog, index) => ({
    catalog,
    namespaces: namespaces[index],
  }))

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
      <div aria-live="polite">
        {PLACES.map(({ name, kinds }) => {
          const here = rows.filter(({ catalog }) =>
            (kinds as readonly string[]).includes(catalog.kind),
          )
          if (!first[name] && here.length === 0) return null
          return (
            <Group key={name} title={name}>
              {first[name]}
              {here.map((row) => (
                <CatalogRow key={row.catalog.name} {...row} />
              ))}
            </Group>
          )
        })}
        {catalogs.error && (
          <Group title="Catalogs">
            <StatusRow name="Catalog file" state="failed" text={catalogs.error.message} />
          </Group>
        )}
      </div>
      {catalogs.data?.length === 0 && (
        <p className="mt-2 text-sm text-gray-600 dark:text-gray-400">
          No catalogs yet. Put your .pyiceberg.yaml file in the config folder, then check again.
        </p>
      )}
    </section>
  )
}
