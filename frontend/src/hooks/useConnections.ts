import { queryOptions, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type {
  AwsStatus,
  Catalog,
  CatalogTable,
  HiveTable,
  LocalStatus,
  TablePreview,
  TablesBelow,
  TableSource,
} from '@/api/types'
import { byPlace } from '@/utils/places'

// Every check calls the user's catalogs, so it only runs when the page opens or on request.
const ONCE = { staleTime: 60_000, retry: false, refetchOnWindowFocus: false } as const

const CATALOGS = queryOptions({
  queryKey: ['connections', 'catalogs'],
  queryFn: async () => byPlace(await api.get<Catalog[]>('/catalogs')),
  ...ONCE,
})

function repeated(name: string, values: string[]) {
  return new URLSearchParams(values.map((value) => [name, value])).toString()
}

function namespacesIn(catalog: string, parent: string[] = []) {
  return queryOptions({
    queryKey: ['connections', 'namespaces', catalog, ...parent],
    queryFn: () =>
      api.get<string[][]>(
        `/catalogs/${encodeURIComponent(catalog)}/namespaces?${repeated('parent', parent)}`,
      ),
    ...ONCE,
  })
}

export function useCatalogs() {
  return useQuery(CATALOGS)
}

/** The namespaces directly under a parent, or the top ones. */
export function useNamespaces(catalog: string, parent: string[], enabled: boolean) {
  return useQuery({ ...namespacesIn(catalog, parent), enabled })
}

/** The Iceberg and Delta tables in a namespace. Only Glue can have Delta tables. */
export function useCatalogTables(catalog: string, namespace: string[]) {
  return useQuery({
    queryKey: ['connections', 'tables', catalog, ...namespace],
    queryFn: () =>
      api.get<CatalogTable[]>(
        `/catalogs/${encodeURIComponent(catalog)}/tables?${repeated('namespace', namespace)}`,
      ),
    enabled: namespace.length > 0,
    ...ONCE,
  })
}

/** The tables in a namespace that are only folders of Parquet files. Only Glue has them. */
export function useHiveTables(catalog: string, namespace: string[], enabled: boolean) {
  return useQuery({
    queryKey: ['connections', 'hive', catalog, ...namespace],
    queryFn: () =>
      api.get<HiveTable[]>(
        `/catalogs/${encodeURIComponent(catalog)}/hive-tables?${repeated('namespace', namespace)}`,
      ),
    enabled,
    ...ONCE,
  })
}

/** What a table is, without adding it to the library. */
export function useTablePreview(source: TableSource) {
  return useQuery({
    queryKey: ['connections', 'preview', source],
    queryFn: () => api.post<TablePreview>('/tables/preview', source),
    ...ONCE,
  })
}

function tablesBelow(path: string) {
  return queryOptions({
    queryKey: ['connections', 'below', path],
    queryFn: () => api.get<TablesBelow>(`/tables/below?${new URLSearchParams({ path })}`),
    ...ONCE,
  })
}

/** The tables in a folder and in all folders in it. */
export function useTablesBelow(path: string) {
  return useQuery(tablesBelow(path))
}

/** Forgets what a search found, so that the next one looks again. */
export function useForgetTablesBelow() {
  const queryClient = useQueryClient()
  return (path: string) => queryClient.resetQueries({ queryKey: tablesBelow(path).queryKey })
}

/** AWS, the local folders and every catalog, each checked by itself so that a slow one doesn't hold up the others. */
export function useConnections() {
  const queryClient = useQueryClient()
  const aws = useQuery({
    queryKey: ['connections', 'aws'],
    queryFn: () => api.get<AwsStatus>('/aws'),
    ...ONCE,
  })
  const local = useQuery({
    queryKey: ['connections', 'local'],
    queryFn: () => api.get<LocalStatus>('/local-folders'),
    ...ONCE,
  })
  const catalogs = useCatalogs()
  const namespaces = useQueries({
    queries: (catalogs.data ?? []).map(({ name }) => namespacesIn(name)),
  })

  return {
    aws,
    local,
    catalogs,
    namespaces,
    isChecking: [aws, local, catalogs, ...namespaces].some((query) => query.isFetching),
    checkAgain: () => queryClient.invalidateQueries({ queryKey: ['connections'] }),
  }
}
