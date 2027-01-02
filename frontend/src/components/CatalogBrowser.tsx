import { useId, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { AddAll, SelectedTable, TableRow } from '@/components/AddTables'
import { CatalogTitle } from '@/components/CatalogTitle'
import { Input } from '@/components/ui/Input'
import { TextLink } from '@/components/ui/TextLink'
import { useCatalogs, useCatalogTables, useHiveTables, useNamespaces } from '@/hooks/useConnections'
import { useAddTables } from '@/hooks/useLibrary'
import { catalogLink } from '@/utils/catalogLink'
import { parquetLink } from '@/utils/parquetLink'

const NOTE = 'px-4 py-3 text-sm text-gray-600 dark:text-gray-400'
const ROW =
  'block px-4 py-2.5 text-sm text-gray-900 hover:bg-gray-50 dark:text-gray-100 dark:hover:bg-gray-800'

interface Place {
  catalog: string
  namespace: string[]
}

/** A list with a heading that says what is in it. */
function ListSection({ title, children }: { title: string; children: ReactNode }) {
  const id = useId()
  return (
    <section aria-labelledby={id}>
      <h3 id={id} className="px-4 pt-3 pb-1 text-sm font-medium text-gray-900 dark:text-gray-100">
        {title}
      </h3>
      {children}
    </section>
  )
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
          <Link to={catalogLink(name)} className={ROW}>
            <CatalogTitle name={name} kind={kind} />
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
    <ListSection title="Namespaces">
      <ul className="divide-y" aria-label="Namespaces">
        {data.map((each) => (
          <li key={each.join('\0')}>
            <Link to={catalogLink(catalog, each)} className={ROW}>
              {each[each.length - 1]}
            </Link>
          </li>
        ))}
      </ul>
    </ListSection>
  )
}

function TableList({ catalog, namespace }: Place) {
  const { data: tables, error } = useCatalogTables(catalog, namespace)
  // In the address, so that it is still there when you come back from a table.
  const [params, setParams] = useSearchParams()
  const filter = params.get('q') ?? ''
  const adding = useAddTables()

  function setFilter(text: string) {
    const changed = new URLSearchParams(params)
    if (text) changed.set('q', text)
    else changed.delete('q')
    setParams(changed, { replace: true })
  }

  if (error) return <p className={NOTE}>{error.message}.</p>
  if (!tables) return <p className={NOTE}>Loading tables…</p>
  if (tables.length === 0) {
    return <p className={NOTE}>There are no Iceberg or Delta tables in this namespace.</p>
  }
  const shown = tables
    .filter(({ name }) => name.toLowerCase().includes(filter.trim().toLowerCase()))
    .map(({ name: table, format }) => ({
      format,
      source: { kind: 'catalog' as const, catalog, namespace, table },
    }))
  return (
    <ListSection title="Tables">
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
      <AddAll tables={shown} adding={adding} />
      <ul className="max-h-96 divide-y overflow-y-auto" aria-label="Tables">
        {shown.map(({ source, format }) => (
          <TableRow
            key={source.table}
            source={source}
            name={source.table}
            format={format}
            to={catalogLink(catalog, namespace, source.table)}
            busy={adding.progress !== null}
          />
        ))}
      </ul>
    </ListSection>
  )
}

/** Tables in Glue that are only folders of Parquet files. They have no versions to inspect. */
function HiveTables({ catalog, namespace }: Place) {
  const { data: catalogs } = useCatalogs()
  const inGlue = catalogs?.find(({ name }) => name === catalog)?.kind === 'glue'
  const { data: tables, error } = useHiveTables(catalog, namespace, inGlue)
  if (error) return <p className={NOTE}>Hive tables could not be listed: {error.message}.</p>
  if (!tables?.length) return null
  return (
    <ListSection title="Hive tables">
      <p className="px-4 pb-2 text-xs text-gray-600 dark:text-gray-400">
        Folders of Parquet files without versions. They open here but are not added to the library.
      </p>
      <ul className="max-h-96 divide-y overflow-y-auto">
        {tables.map(({ name, location, partitioned_by: keys }) => (
          <li key={name}>
            <Link to={parquetLink(location, { catalog })} className={ROW}>
              {name}{' '}
              {keys.length > 0 && (
                <span className="ml-1 text-gray-500 dark:text-gray-400">by {keys.join(', ')}</span>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </ListSection>
  )
}

/** What a namespace has in it. */
function Namespace({ catalog, namespace }: Place) {
  return (
    <>
      <NamespaceList catalog={catalog} namespace={namespace} />
      {namespace.length > 0 && (
        <>
          <TableList
            // A new list for each namespace, so that nothing carries over from the last one.
            key={[catalog, ...namespace].join('\0')}
            catalog={catalog}
            namespace={namespace}
          />
          <HiveTables catalog={catalog} namespace={namespace} />
        </>
      )}
    </>
  )
}

/** Goes from the catalogs to a namespace and a table in it, and adds tables. */
export function CatalogBrowser() {
  const [params] = useSearchParams()
  const catalog = params.get('catalog')
  const namespace = params.getAll('namespace')
  const table = namespace.length > 0 ? params.get('table') : null
  const trail = catalog
    ? [catalog, ...namespace].map((label, depth) => ({
        label,
        to: catalogLink(catalog, namespace.slice(0, depth)),
      }))
    : []
  if (catalog && table) trail.push({ label: table, to: catalogLink(catalog, namespace, table) })

  return (
    <>
      <div className="card mt-3 divide-y">
        {catalog && (
          <nav
            aria-label="Place in the catalog"
            className="flex flex-wrap gap-x-2 px-4 py-2.5 text-sm"
          >
            {[{ label: 'Catalogs', to: '/tables/add' }, ...trail].map(
              ({ label, to }, index, all) => (
                <span key={to} className="flex gap-x-2">
                  {index > 0 && <span aria-hidden>/</span>}
                  {index === all.length - 1 ? (
                    <span
                      aria-current="page"
                      className="font-medium text-gray-900 dark:text-gray-100"
                    >
                      {label}
                    </span>
                  ) : (
                    <TextLink to={to}>{label}</TextLink>
                  )}
                </span>
              ),
            )}
          </nav>
        )}
        {!catalog && <CatalogList />}
        {catalog && !table && <Namespace catalog={catalog} namespace={namespace} />}
      </div>
      {catalog && table && (
        <SelectedTable source={{ kind: 'catalog', catalog, namespace, table }} name={table} />
      )}
    </>
  )
}
