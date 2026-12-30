import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { LibraryTable, TableSource } from '@/api/types'

const TABLES_KEY = ['library']

export function useTables() {
  return useQuery({ queryKey: TABLES_KEY, queryFn: () => api.get<LibraryTable[]>('/tables') })
}

export function useTable(id: number) {
  return useQuery({
    queryKey: [...TABLES_KEY, id],
    queryFn: () => api.get<LibraryTable>(`/tables/${id}`),
  })
}

/** Runs a change, then puts the table it returns in every list and page that shows it. */
function useTableChange<T>(change: (input: T) => Promise<LibraryTable>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: change,
    onSuccess: (table) => {
      queryClient.setQueryData([...TABLES_KEY, table.id], table)
      return queryClient.invalidateQueries({ queryKey: TABLES_KEY, exact: true })
    },
  })
}

export function useAddTable() {
  return useTableChange((source: TableSource) => api.post<LibraryTable>('/tables', source))
}

export function useCheckTable(id: number) {
  return useTableChange(() => api.post<LibraryTable>(`/tables/${id}/check`))
}

export function useRenameTable(id: number) {
  return useTableChange((name: string) => api.patch<LibraryTable>(`/tables/${id}`, { name }))
}

export function useRemoveTable(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.delete(`/tables/${id}`),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: [...TABLES_KEY, id] })
      return queryClient.invalidateQueries({ queryKey: TABLES_KEY, exact: true })
    },
  })
}
