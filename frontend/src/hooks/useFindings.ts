import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { Finding, TableFindings } from '@/api/types'
import { DASHBOARD_KEY } from './useDashboard'
import { TABLES_KEY } from './useLibrary'

const findingsKey = (id: number) => [...TABLES_KEY, id, 'findings']

export function useFindings(id: number) {
  return useQuery({
    queryKey: findingsKey(id),
    queryFn: () => api.get<TableFindings>(`/tables/${id}/findings`),
  })
}

interface Change {
  id: number
  dismissed: boolean
  note?: string
}

/** Dismisses a finding of a table, or restores it. */
export function useChangeFinding(tableId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...change }: Change) => api.patch<Finding>(`/findings/${id}`, change),
    // Also after an error: it can have changed in another window. Waits, so that the button stays
    // disabled until the list is right.
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: findingsKey(tableId) }),
        queryClient.invalidateQueries({ queryKey: DASHBOARD_KEY }),
      ]),
  })
}
