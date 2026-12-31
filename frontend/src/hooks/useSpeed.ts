import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { SpeedChoice, SpeedRequest, SpeedTests, Task } from '@/api/types'
import { TABLES_KEY } from './useLibrary'
import { TASKS_KEY } from './useTasks'

/** The speed tests of a table. They are loaded again when one of its tasks ends. */
export function useSpeedTests(id: number) {
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'speed'],
    queryFn: () => api.get<SpeedTests>(`/tables/${id}/speed-tests`),
  })
}

/** The two versions to test, and starting it. */
export function useSpeedChoice(id: number, before: string, after: string) {
  const queryClient = useQueryClient()
  const versions = new URLSearchParams({ before, after })
  const choice = useQuery({
    queryKey: [...TABLES_KEY, id, 'speed', before, after],
    queryFn: () => api.get<SpeedChoice>(`/tables/${id}/speed-tests/choice?${versions}`),
  })
  const start = useMutation({
    mutationFn: (request: SpeedRequest) =>
      api.post<Task>(`/tables/${id}/speed-tests?${versions}`, request),
    onSettled: () => queryClient.invalidateQueries({ queryKey: TASKS_KEY }),
  })
  return { choice, start }
}
