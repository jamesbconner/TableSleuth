import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { Sample, Task } from '@/api/types'
import type { Owner } from '@/utils/parquetLink'
import { fileQuery, useFileTask } from './useFileTask'
import { useStart } from './useInspection'

/** The rows that a task read. The server drops them after an hour. */
export function useSampleRows(task: Task | undefined) {
  const id = task?.status === 'completed' ? task.id : undefined
  return useQuery({
    queryKey: ['sample', id],
    queryFn: () => api.get<Sample>(`/samples/${id}`),
    enabled: id !== undefined,
    // They never change.
    staleTime: Infinity,
    retry: false,
  })
}

export function useSampleTable(id: number, version: string) {
  return useStart(`/tables/${id}/snapshots/${version}/sample`)
}

/** Reads rows of a Parquet file, and finds the newest task that did. */
export function useSampleFile(path: string, owner: Owner) {
  return {
    task: useFileTask('sample_file', path, owner),
    start: useStart(`/parquet/sample?${fileQuery(path, owner)}`),
  }
}
