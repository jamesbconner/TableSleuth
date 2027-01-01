import type { ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import type { CatalogTable, LibraryTable, TableSource } from '@/api/types'
import { TablePreview } from '@/components/TablePreview'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { TextLink } from '@/components/ui/TextLink'
import { useCatalogs, useCatalogTables, useHiveTables, useNamespaces } from '@/hooks/useConnections'
import { useAddTable, useAddTables, useTables } from '@/hooks/useLibrary'
import { catalogLink } from '@/utils/catalogLink'
import { CATALOG_KINDS } from '@/utils/catalogKinds'
import { FORMATS } from '@/utils/formats'
import { parquetLink } from '@/utils/parquetLink'
import { sourceAddress } from '@/utils/source'

const NOTE = 'px-4 py-3 text-sm text-gray-600 dark:text-gray-400'
const ROW =
  'block px-4 py-2.5 text-sm text-gray-900 hover:bg-gray-50 dark:text-gray-100 dark:hover:bg-gray-800'

const ERROR = 'mt-1 text-xs text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'

type CatalogSource = Extract<TableSource, { kind: 'catalog' }>

interface Place {
  catalog: string
  namespace: string[]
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
          <Link to={catalogLink(catalog, each)} className={ROW}>
            {each[each.length - 1]}
          </Link>
        </li>
      ))}
    </ul>
  )
}

function findIn(library: LibraryTable[] | undefined, source: TableSource) {
  return library?.find((table) => sourceAddress(table.source) === sourceAddress(source))
}

interface AddAllProps {
  sources: TableSource[]
  adding: ReturnType<typeof useAddTables>
}

/** Adds every table in the list that is not in the library yet. */
function AddAll({ sources, adding }: AddAllProps) {
  const { data: library } = useTables()
  const { progress, failures, start, stop } = adding
  const missing = library ? sources.filter((source) => !findIn(library, source)) : []
  if (!progress && missing.length < 2 && failures.length === 0) return null

  return (
    <div className="px-4 py-2 text-sm">
      <div className="flex items-center justify-between gap-4">
        <p role="status" className="text-gray-600 dark:text-gray-400">
          {progress && `Checking table ${progress.current} of ${progress.total}…`}
        </p>
        {(progress || missing.length > 1) && (
          <Button variant="quiet" onClick={progress ? stop : () => void start(missing)}>
            {progress ? 'Stop' : `Add all ${missing.length}`}
          </Button>
        )}
      </div>
      {failures.length > 0 && (
        <div role="alert" className={`max-h-40 overflow-y-auto ${ERROR}`}>
          <ul className="space-y-1">
            {failures.map(({ item: source, message }) => (
              <li key={sourceAddress(source)}>
                {source.kind === 'catalog' && source.table} could not be added: {message}.
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

interface TableProps {
  source: CatalogSource
  format: CatalogTable['format']
  busy: boolean
}

interface AddOneProps {
  source: CatalogSource
  busy?: boolean
  variant?: 'primary' | 'quiet'
  children: ReactNode
}

/** Adds a table, or leads to it when the library has it. */
function AddOne({ source, busy = false, variant = 'quiet', children }: AddOneProps) {
  const { data: library } = useTables()
  const add = useAddTable()
  const added = findIn(library, source)

  return (
    <>
      <div className="flex items-center justify-between gap-4">
        {children}
        {added ? (
          <TextLink
            to={`/tables/${added.id}`}
            className="px-2 py-1 text-xs font-medium whitespace-nowrap"
          >
            In the library
          </TextLink>
        ) : (
          <Button
            variant={variant}
            aria-label={`Add ${source.table}`}
            disabled={add.isPending || busy}
            onClick={() => add.mutate(source)}
          >
            {add.isPending ? 'Checking…' : 'Add'}
          </Button>
        )}
      </div>
      {add.error && (
        <p role="alert" className={ERROR}>
          {add.error.message}.
        </p>
      )}
    </>
  )
}

function TableRow({ source, format, busy }: TableProps) {
  const { catalog, namespace, table } = source
  return (
    <li className="px-4 py-2 text-sm">
      <AddOne source={source} busy={busy}>
        <div className="min-w-0 break-words">
          {busy ? (
            // Leaving the list would stop adding its tables.
            <span className="text-gray-900 dark:text-gray-100">{table}</span>
          ) : (
            <TextLink to={catalogLink(catalog, namespace, table)}>{table}</TextLink>
          )}{' '}
          <span className="ml-1 text-gray-500 dark:text-gray-400">{FORMATS[format]}</span>
        </div>
      </AddOne>
    </li>
  )
}

/** One table of a namespace, before it is added. */
function SelectedTable({ source }: { source: CatalogSource }) {
  return (
    <section aria-labelledby="selected" className="mt-4">
      <AddOne source={source} variant="primary">
        <h3
          id="selected"
          className="min-w-0 font-medium break-words text-gray-900 dark:text-gray-100"
        >
          {source.table}
        </h3>
      </AddOne>
      <TablePreview source={source} />
    </section>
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
      <AddAll sources={shown.map(({ source }) => source)} adding={adding} />
      <ul className="max-h-96 divide-y overflow-y-auto" aria-label="Tables">
        {shown.map(({ source, format }) => (
          <TableRow
            key={source.table}
            source={source}
            format={format}
            busy={adding.progress !== null}
          />
        ))}
      </ul>
    </>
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
    <section aria-labelledby="hive">
      <h3 id="hive" className="px-4 pt-3 text-sm font-medium text-gray-900 dark:text-gray-100">
        Hive tables
      </h3>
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
    </section>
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
        <SelectedTable source={{ kind: 'catalog', catalog, namespace, table }} />
      )}
    </>
  )
}
