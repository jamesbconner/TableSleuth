import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { Sample, SampleRequest, Task } from '@/api/types'
import type { Owner } from '@/utils/parquetLink'
import { fileQuery, useFileTask } from './useFileTask'
import { TASKS_KEY } from './useTasks'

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

/** Starts a task that reads rows. */
function useStartSample(path: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (request: SampleRequest) => api.post<Task>(path, request),
    onSettled: () => queryClient.invalidateQueries({ queryKey: TASKS_KEY }),
  })
}

export function useSampleTable(id: number, version: string) {
  return useStartSample(`/tables/${id}/snapshots/${version}/sample`)
}

/** Reads rows of a Parquet file, and finds the newest task that did. */
export function useSampleFile(path: string, owner: Owner) {
  return {
    task: useFileTask('sample_file', path, owner),
    start: useStartSample(`/parquet/sample?${fileQuery(path, owner)}`),
  }
}
