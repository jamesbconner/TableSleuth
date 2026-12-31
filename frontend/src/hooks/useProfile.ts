import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { Profiles, Task } from '@/api/types'
import type { Owner } from '@/utils/parquetLink'
import { fileQuery, useFileTask } from './useFileTask'
import { TABLES_KEY } from './useLibrary'
import { TASKS_KEY } from './useTasks'

function useStartProfile(address: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (columns: string[]) => api.post<Task>(address, { columns }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: TASKS_KEY }),
  })
}

export type StartProfile = ReturnType<typeof useStartProfile>

/** The profiles of a table's version. They are loaded again when one of its tasks ends. */
export function useTableProfiles(id: number, version: string) {
  const address = `/tables/${id}/snapshots/${version}/profiles`
  const found = useQuery({
    queryKey: [...TABLES_KEY, id, 'profiles', version],
    queryFn: () => api.get<Profiles>(address),
  })
  return { found, start: useStartProfile(address) }
}

/** The profiles of a Parquet file, and the newest task that made some. */
export function useFileProfiles(path: string, owner: Owner) {
  const address = `/parquet/profiles?${fileQuery(path, owner)}`
  const task = useFileTask('profile_file', path, owner)
  const done = task?.status === 'completed' ? task.id : null
  const found = useQuery({
    queryKey: ['profiles', address, done],
    queryFn: () => api.get<Profiles>(address),
    // The earlier ones stay on the screen until the new ones are there.
    placeholderData: (previous) => previous,
  })
  return { task, found, start: useStartProfile(address) }
}
