import type { LibraryTable } from '@/api/types'
import { useCatalogs } from './useConnections'

/**
 * Tells which of these tables name a catalog that is no longer configured. A table only remembers
 * the name, so this happens when a catalog is renamed. Says nothing until the catalogs are known.
 */
export function useLostCatalogs(tables: LibraryTable[] = []) {
  const { data: catalogs } = useCatalogs()
  const names = new Set(catalogs?.map(({ name }) => name))
  const lost = catalogs
    ? tables.filter(({ source }) => source.kind === 'catalog' && !names.has(source.catalog))
    : []
  const catalogsLost = lost.flatMap(({ source }) =>
    source.kind === 'catalog' ? [source.catalog] : [],
  )
  return { tables: lost, catalogs: [...new Set(catalogsLost)].sort() }
}
