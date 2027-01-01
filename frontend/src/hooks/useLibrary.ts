import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { api, ApiError } from '@/api/client'
import type { LibraryTable, MaintenanceStatus, TableSource } from '@/api/types'

export const TABLES_KEY = ['library']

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
    onSuccess: (table) => queryClient.setQueryData([...TABLES_KEY, table.id], table),
    // Also after an error: the table can have been added or removed in another window.
    onSettled: () => queryClient.invalidateQueries({ queryKey: TABLES_KEY, exact: true }),
  })
}

export function useAddTable() {
  return useTableChange((source: TableSource) => api.post<LibraryTable>('/tables', source))
}

interface Failure<T> {
  item: T
  message: string
}

/** Does something with each table, one after the other, so that many don't flood a catalog. */
function useOneByOne<T>(work: (item: T) => Promise<unknown>) {
  const [progress, setProgress] = useState<{ current: number; total: number } | null>(null)
  const [failures, setFailures] = useState<Failure<T>[]>([])
  const stopped = useRef(false)

  // Leaving the page stops it too.
  useEffect(
    () => () => {
      stopped.current = true
    },
    [],
  )

  async function start(items: T[]) {
    stopped.current = false
    setFailures([])
    for (const [index, item] of items.entries()) {
      if (stopped.current) break
      setProgress({ current: index + 1, total: items.length })
      try {
        await work(item)
      } catch (error) {
        const message = error instanceof Error ? error.message : 'Unknown error'
        setFailures((earlier) => [...earlier, { item, message }])
      }
    }
    setProgress(null)
  }

  function stop() {
    stopped.current = true
  }

  return { progress, failures, start, stop }
}

export function useAddTables() {
  const { mutateAsync: add } = useAddTable()
  return useOneByOne(async (source: TableSource) => {
    try {
      await add(source)
    } catch (error) {
      // 409: it is in the library already, which is what was asked for.
      if (!(error instanceof ApiError && error.status === 409)) throw error
    }
  })
}

/** Reads tables from another catalog, if that has the same ones. Everything known is kept. */
export function useMoveTables() {
  const { mutateAsync: move } = useTableChange(
    ({ table, catalog }: { table: LibraryTable; catalog: string }) =>
      api.put<LibraryTable>(`/tables/${table.id}/catalog`, { catalog }),
  )
  return useOneByOne(move)
}

/** How AWS's maintenance is going, for a table in S3 Tables. */
export function useMaintenance(id: number, enabled: boolean) {
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'maintenance'],
    queryFn: () => api.get<MaintenanceStatus>(`/tables/${id}/maintenance`),
    enabled,
    // Each time takes several requests to AWS.
    staleTime: 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  })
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
