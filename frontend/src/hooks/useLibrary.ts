import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { api, ApiError } from '@/api/client'
import type { LibraryTable, MaintenanceStatus, TableSource } from '@/api/types'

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
    onSuccess: (table) => queryClient.setQueryData([...TABLES_KEY, table.id], table),
    // Also after an error: the table can have been added or removed in another window.
    onSettled: () => queryClient.invalidateQueries({ queryKey: TABLES_KEY, exact: true }),
  })
}

export function useAddTable() {
  return useTableChange((source: TableSource) => api.post<LibraryTable>('/tables', source))
}

interface Failure {
  source: TableSource
  message: string
}

/** Adds tables one after the other, so that a big namespace doesn't flood its catalog. */
export function useAddTables() {
  const { mutateAsync: add } = useAddTable()
  const [progress, setProgress] = useState<{ current: number; total: number } | null>(null)
  const [failures, setFailures] = useState<Failure[]>([])
  const stopped = useRef(false)

  // Leaving the page stops it too.
  useEffect(
    () => () => {
      stopped.current = true
    },
    [],
  )

  async function start(sources: TableSource[]) {
    stopped.current = false
    setFailures([])
    for (const [index, source] of sources.entries()) {
      if (stopped.current) break
      setProgress({ current: index + 1, total: sources.length })
      try {
        await add(source)
      } catch (error) {
        // 409: it is in the library already, which is what was asked for.
        if (error instanceof ApiError && error.status === 409) continue
        const message = error instanceof Error ? error.message : 'Unknown error'
        setFailures((earlier) => [...earlier, { source, message }])
      }
    }
    setProgress(null)
  }

  function stop() {
    stopped.current = true
  }

  return { progress, failures, start, stop }
}

function maintenanceKey(id: number) {
  return [...TABLES_KEY, id, 'maintenance']
}

/** How AWS's maintenance is going, for a table in S3 Tables. */
export function useMaintenance(id: number, enabled: boolean) {
  return useQuery({
    queryKey: maintenanceKey(id),
    queryFn: () => api.get<MaintenanceStatus>(`/tables/${id}/maintenance`),
    enabled,
    // Each time takes several requests to AWS.
    staleTime: 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  })
}

export function useCheckTable(id: number) {
  const queryClient = useQueryClient()
  return useTableChange(() => {
    void queryClient.invalidateQueries({ queryKey: maintenanceKey(id) })
    return api.post<LibraryTable>(`/tables/${id}/check`)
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
