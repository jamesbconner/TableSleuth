import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type {
  ConsoleRequest,
  ConsoleResult,
  ConsoleState,
  Snapshot,
  SnapshotPage,
  Task,
} from '@/api/types'
import { TABLES_KEY } from './useLibrary'
import { isActive, TASKS_KEY, useLiveTasks, useTasks } from './useTasks'

const CONSOLE_KEY = ['console']

/** Whether the console is on, its limits, and what was run in it. */
export function useConsole() {
  return useQuery({ queryKey: CONSOLE_KEY, queryFn: () => api.get<ConsoleState>('/console') })
}

export function useRunQuery() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (request: ConsoleRequest) => api.post<Task>('/console/queries', request),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: CONSOLE_KEY, exact: true })
      return queryClient.invalidateQueries({ queryKey: TASKS_KEY })
    },
  })
}

/** The task that runs or ran a query, with its rows while they are kept. */
export function useQueryResult(queryId: number | undefined) {
  const { live } = useLiveTasks()
  const { data: tasks } = useTasks(live)
  const task = tasks?.find(
    ({ task_type: type, arguments: given }) =>
      type === 'run_query' && given.query_id === `${queryId}`,
  )
  const ended = task !== undefined && !isActive(task)
  const result = useQuery({
    queryKey: [...CONSOLE_KEY, 'result', task?.id],
    queryFn: () => api.get<ConsoleResult>(`/console/results/${task?.id}`),
    enabled: ended,
    // They never change.
    staleTime: Infinity,
    retry: false,
  })
  return { task, result }
}

/** The newest versions of some tables that can still be read, by the table's id. */
export function useVersions(tableIds: number[]): Map<number, Snapshot[]> {
  const ids = [...new Set(tableIds)]
  return useQueries({
    queries: ids.map((id) => ({
      queryKey: [...TABLES_KEY, id, 'versions'],
      queryFn: () => api.get<SnapshotPage>(`/tables/${id}/snapshots?limit=200`),
    })),
    combine: (found) =>
      new Map(
        found.flatMap(({ data }, index) =>
          data ? [[ids[index], data.snapshots.filter((each) => each.in_table)]] : [],
        ),
      ),
  })
}
