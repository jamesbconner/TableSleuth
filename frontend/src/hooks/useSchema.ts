import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { SnapshotSchema, TableDetails, TableSchema, Version3 } from '@/api/types'
import { TABLES_KEY } from './useLibrary'

export function useSchema(id: number) {
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'schema'],
    queryFn: () => api.get<TableSchema>(`/tables/${id}/schema`),
  })
}

/** The columns of one version. They never change. */
export function useVersionSchema(id: number, version: string) {
  const path = `/tables/${id}/snapshots/${encodeURIComponent(version)}/schema`
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'schema', version],
    queryFn: () => api.get<SnapshotSchema>(path),
  })
}

/** Branches, properties and layout, or null when no inspection has read them. */
export function useDetails(id: number) {
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'details'],
    queryFn: () => api.get<TableDetails | null>(`/tables/${id}/details`),
  })
}

/** What version 3 of the Iceberg format means for a table, or null before its inspection. */
export function useVersion3(id: number) {
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'version-3'],
    queryFn: () => api.get<Version3 | null>(`/tables/${id}/version-3`),
  })
}
