import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { RowChanges, Task } from '@/api/types'
import { TASKS_KEY } from './useTasks'

/** The changed rows that a task found. The server drops them after an hour. */
export function useRowChanges(task: Task | undefined) {
  const id = task?.status === 'completed' ? task.id : undefined
  return useQuery({
    queryKey: ['row-changes', id],
    queryFn: () => api.get<RowChanges>(`/row-changes/${id}`),
    enabled: id !== undefined,
    // They never change.
    staleTime: Infinity,
    retry: false,
  })
}

/** Starts a task that compares the rows of two versions. */
export function useCompareRows(id: number, before: string, after: string) {
  const queryClient = useQueryClient()
  const versions = new URLSearchParams({ before, after })
  return useMutation({
    mutationFn: (key: string[]) =>
      api.post<Task>(`/tables/${id}/comparison/rows?${versions}`, { key }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: TASKS_KEY }),
  })
}
