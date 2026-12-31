import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { SkipCheck, SkipRequest, Task } from '@/api/types'
import type { Owner } from '@/utils/parquetLink'
import { fileQuery, useFileTask } from './useFileTask'
import { TASKS_KEY } from './useTasks'

/** The newest check of what can be skipped in a Parquet file, and starting one. */
export function useSkipping(path: string, owner: Owner) {
  const queryClient = useQueryClient()
  const task = useFileTask('check_file', path, owner)
  const { data: found, error } = useQuery({
    queryKey: ['checks', task?.id],
    queryFn: () => api.get<SkipCheck>(`/parquet/checks/${task?.id}`),
    enabled: task?.status === 'completed',
    // A check never changes.
    staleTime: Infinity,
  })
  const start = useMutation({
    mutationFn: (request: SkipRequest) =>
      api.post<Task>(`/parquet/checks?${fileQuery(path, owner)}`, request),
    onSettled: () => queryClient.invalidateQueries({ queryKey: TASKS_KEY }),
  })
  return { task, found, error, start }
}
