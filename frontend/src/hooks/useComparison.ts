import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { TableComparison } from '@/api/types'
import { useStart } from './useInspection'
import { TABLES_KEY } from './useLibrary'

export const CHANGES_PAGE = 50

export function useComparison(
  id: number,
  before: string,
  after: string,
  change: string,
  page: number,
) {
  const query = new URLSearchParams({ before, after })
  if (change) query.set('change', change)
  query.set('limit', `${CHANGES_PAGE}`)
  query.set('offset', `${(page - 1) * CHANGES_PAGE}`)
  const versions = `${before} ${after}`
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'comparison', versions, query.toString()],
    queryFn: () => api.get<TableComparison>(`/tables/${id}/comparison?${query}`),
    enabled: before !== '' && after !== '',
    // Keeps the last page on the screen while the next one loads, but never other versions'.
    placeholderData: (previous, last) => (last?.queryKey[3] === versions ? previous : undefined),
  })
}

/** Lists the files that a comparison needs and that aren't stored. */
export function usePrepareComparison(id: number, before: string, after: string) {
  return useStart(`/tables/${id}/comparison?${new URLSearchParams({ before, after })}`)
}
