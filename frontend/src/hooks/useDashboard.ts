import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api } from '@/api/client'
import type { Dashboard, RecentChanges, Task } from '@/api/types'
import { TABLES_KEY } from './useLibrary'
import { isActive } from './useTasks'

export const DASHBOARD_KEY = ['dashboard']

/** What matters about all tables. It is loaded again when one of the given tasks ends. */
export function useDashboard(tasks?: Task[]) {
  const queryClient = useQueryClient()
  const ended = tasks
    ?.filter((task) => !isActive(task))
    .map((task) => task.id)
    .join()
  const seen = useRef<string>(undefined)
  useEffect(() => {
    if (ended === undefined) return
    if (seen.current !== undefined && seen.current !== ended) {
      void queryClient.invalidateQueries({ queryKey: DASHBOARD_KEY })
      // Also what is known of each table, such as its findings.
      void queryClient.invalidateQueries({ queryKey: TABLES_KEY })
    }
    seen.current = ended
  }, [ended, queryClient])

  return useQuery({
    queryKey: DASHBOARD_KEY,
    queryFn: () => api.get<Dashboard>('/dashboard'),
    // Findings change on other pages too.
    staleTime: 0,
  })
}

/** The newest changes, of tables with a text in their name. Loaded again with the dashboard. */
export function useChanges(limit: number, search: string) {
  const query = new URLSearchParams({ limit: `${limit}`, search })
  return useQuery({
    queryKey: [...DASHBOARD_KEY, 'changes', limit, search],
    queryFn: () => api.get<RecentChanges>(`/changes?${query}`),
    staleTime: 0,
    // So that the page doesn't jump while the next ones load.
    placeholderData: keepPreviousData,
  })
}
