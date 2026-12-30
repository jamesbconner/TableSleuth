import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import type { TableSource } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { TextLink } from '@/components/ui/TextLink'
import { useCatalogs, useCatalogTables, useNamespaces } from '@/hooks/useConnections'
import { useAddTable, useTables } from '@/hooks/useLibrary'
import { CATALOG_KINDS } from '@/utils/catalogKinds'
import { sourceAddress } from '@/utils/source'

const NOTE = 'px-4 py-3 text-sm text-gray-600 dark:text-gray-400'
const ROW =
  'block px-4 py-2.5 text-sm text-gray-900 hover:bg-gray-50 dark:text-gray-100 dark:hover:bg-gray-800'

interface Place {
  catalog: string
  namespace: string[]
}

/** The address of a place in a catalog, so that it can be bookmarked and the back button works. */
function linkTo({ catalog, namespace }: Place): string {
  const pairs = [['catalog', catalog], ...namespace.map((part) => ['namespace', part])]
  return `?${new URLSearchParams(pairs)}`
}

function CatalogList() {
  const { data: catalogs, error } = useCatalogs()
  if (error) return <p className={NOTE}>{error.message}.</p>
  if (!catalogs) return <p className={NOTE}>Loading…</p>
  if (catalogs.length === 0) {
    return (
      <p className={NOTE}>No catalogs yet. Put your .pyiceberg.yaml file in the config folder.</p>
    )
  }
  return (
    <ul className="divide-y">
      {catalogs.map(({ name, kind }) => (
        <li key={name}>
          <Link to={linkTo({ catalog: name, namespace: [] })} className={ROW}>
            {name}{' '}
            <span className="ml-1 text-gray-500 dark:text-gray-400">{CATALOG_KINDS[kind]}</span>
          </Link>
        </li>
      ))}
    </ul>
  )
}

function NamespaceList({ catalog, namespace }: Place) {
  const { data: catalogs } = useCatalogs()
  const kind = catalogs?.find(({ name }) => name === catalog)?.kind
  const nested = namespace.length > 0
  // Only general REST catalogs can have namespaces inside others.
  const { data, error, isLoading } = useNamespaces(catalog, namespace, !nested || kind === 'rest')

  if (error) return <p className={NOTE}>{error.message}.</p>
  if (isLoading) return <p className={NOTE}>Loading namespaces…</p>
  if (!data?.length) return nested ? null : <p className={NOTE}>This catalog has no namespaces.</p>
  return (
    <ul className="divide-y" aria-label="Namespaces">
      {data.map((each) => (
        <li key={each.join('\0')}>
          <Link to={linkTo({ catalog, namespace: each })} className={ROW}>
            {each[each.length - 1]}
          </Link>
        </li>
      ))}
    </ul>
  )
}

function TableRow({ source, name }: { source: TableSource; name: string }) {
  const { data: library } = useTables()
  const add = useAddTable()
  const added = library?.find((table) => sourceAddress(table.source) === sourceAddress(source))

  return (
    <li className="px-4 py-2 text-sm">
      <div className="flex items-center justify-between gap-4">
        <span className="min-w-0 break-words text-gray-900 dark:text-gray-100">{name}</span>
        {added ? (
          <TextLink
            to={`/tables/${added.id}`}
            className="px-2 py-1 text-xs font-medium whitespace-nowrap"
          >
            In the library
          </TextLink>
        ) : (
          <Button
            variant="quiet"
            aria-label={`Add ${name}`}
            disabled={add.isPending}
            onClick={() => add.mutate(source)}
          >
            {add.isPending ? 'Checking…' : 'Add'}
          </Button>
        )}
      </div>
      {add.error && (
        <p
          role="alert"
          className="mt-1 text-xs text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]"
        >
          {add.error.message}.
        </p>
      )}
    </li>
  )
}

function TableList({ catalog, namespace }: Place) {
  const { data: tables, error } = useCatalogTables(catalog, namespace)
  const [filter, setFilter] = useState('')
  if (error) return <p className={NOTE}>{error.message}.</p>
  if (!tables) return <p className={NOTE}>Loading tables…</p>
  if (tables.length === 0) {
    return <p className={NOTE}>There are no Iceberg tables in this namespace.</p>
  }
  const shown = tables.filter((name) => name.toLowerCase().includes(filter.trim().toLowerCase()))
  return (
    <>
      {tables.length > 10 && (
        <div className="px-4 py-2">
          <Input
            type="search"
            aria-label="Filter this list"
            placeholder={`Filter ${tables.length} tables`}
            className="w-full"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
          />
        </div>
      )}
      {shown.length === 0 && <p className={NOTE}>No table matches this filter.</p>}
      <ul className="max-h-96 divide-y overflow-y-auto" aria-label="Tables">
        {shown.map((table) => (
          <TableRow
            key={table}
            name={table}
            source={{ kind: 'catalog', catalog, namespace, table }}
          />
        ))}
      </ul>
    </>
  )
}

/** Goes from the catalogs to a namespace, and adds the tables in it. */
export function CatalogBrowser() {
  const [params] = useSearchParams()
  const catalog = params.get('catalog')
  const namespace = params.getAll('namespace')
  const trail = catalog
    ? [catalog, ...namespace].map((label, depth) => ({
        label,
        to: linkTo({ catalog, namespace: namespace.slice(0, depth) }),
      }))
    : []

  return (
    <div className="card mt-3 divide-y">
      {catalog && (
        <nav
          aria-label="Place in the catalog"
          className="flex flex-wrap gap-x-2 px-4 py-2.5 text-sm"
        >
          {[{ label: 'Catalogs', to: '?' }, ...trail].map(({ label, to }, index, all) => (
            <span key={to} className="flex gap-x-2">
              {index > 0 && <span aria-hidden>/</span>}
              {index === all.length - 1 ? (
                <span aria-current="page" className="font-medium text-gray-900 dark:text-gray-100">
                  {label}
                </span>
              ) : (
                <TextLink to={to}>{label}</TextLink>
              )}
            </span>
          ))}
        </nav>
      )}
      {!catalog && <CatalogList />}
      {catalog && <NamespaceList catalog={catalog} namespace={namespace} />}
      {catalog && namespace.length > 0 && (
        // A new list for each namespace, so that a filter doesn't carry over.
        <TableList key={namespace.join('\0')} catalog={catalog} namespace={namespace} />
      )}
    </div>
  )
}
