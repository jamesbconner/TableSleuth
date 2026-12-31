import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { Sample, Task } from '@/api/types'
import type { Owner } from '@/utils/parquetLink'
import { useStart } from './useInspection'
import { useLiveTasks, useTasks } from './useTasks'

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
export function useSampleFile(path: string, { catalog, table }: Owner) {
  const { live } = useLiveTasks()
  const { data: tasks } = useTasks(live)
  const query = new URLSearchParams({ path })
  if (catalog) query.set('catalog', catalog)
  if (table) query.set('table', table)
  return {
    task: tasks?.find(
      ({ task_type: type, table_id: tableId, arguments: given }) =>
        type === 'sample_file' &&
        given.path === path &&
        (given.catalog ?? '') === (catalog ?? '') &&
        `${tableId ?? ''}` === (table ?? ''),
    ),
    start: useStart(`/parquet/sample?${query}`),
  }
}
