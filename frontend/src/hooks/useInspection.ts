import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api } from '@/api/client'
import { readAll } from '@/api/readAll'
import type {
  Inspection,
  SnapshotDetails,
  SnapshotPage,
  TableDetails,
  Task,
  Trend,
} from '@/api/types'
import { TABLES_KEY } from './useLibrary'
import { isActive, TASKS_KEY, useLiveTasks } from './useTasks'

const PAGE = 50

/** The most that the server gives at once. */
const MOST = 500

/**
 * The newest inspection of a table and the newest reading of older versions, kept up to date. When
 * one of them ends, everything the page shows about the table is loaded again.
 */
export function useTableTasks(id: number) {
  const queryClient = useQueryClient()
  const { live } = useLiveTasks()
  const { data: tasks } = useQuery({
    queryKey: [...TASKS_KEY, 'table', id],
    queryFn: () => api.get<Task[]>(`/tasks?table_id=${id}&limit=50`),
    refetchInterval: live ? false : 5_000,
  })

  const ended = tasks
    ?.filter((task) => !isActive(task))
    .map((task) => task.id)
    .join()
  const seen = useRef<string>(undefined)
  useEffect(() => {
    if (ended === undefined) return
    if (seen.current !== undefined && seen.current !== ended) {
      void queryClient.invalidateQueries({ queryKey: [...TABLES_KEY, id] })
    }
    seen.current = ended
  }, [ended, id, queryClient])

  const forSnapshot = (type: string) => (snapshotId: string) =>
    tasks?.find((task) => task.task_type === type && task.arguments.snapshot_id === snapshotId)

  const forVersions = (type: string) => (before: string, after: string) =>
    tasks?.find(
      ({ task_type: each, arguments: given }) =>
        each === type && given.before === before && given.after === after,
    )

  return {
    inspection: tasks?.find((task) => task.task_type === 'inspect'),
    older: tasks?.find((task) => task.task_type === 'read_older_versions'),
    listing: forSnapshot('list_files'),
    sampling: forSnapshot('sample'),
    profiling: forSnapshot('profile'),
    unused: tasks?.find((task) => task.task_type === 'find_unused_files'),
    testing: forVersions('speed_test'),
    comparing: forVersions('compare_rows'),
  }
}

/** Starts a task, and shows it. */
export function useStart(path: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<Task>(path),
    onSettled: () => queryClient.invalidateQueries({ queryKey: TASKS_KEY }),
  })
}

export function useInspect(id: number) {
  return useStart(`/tables/${id}/inspections`)
}

export function useReadOlder(id: number) {
  return useStart(`/tables/${id}/older-versions`)
}

/** The newest inspection that came to an end, or null when there is none. */
export function useLastInspection(id: number) {
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'inspections'],
    queryFn: () => api.get<Inspection[]>(`/tables/${id}/inspections?limit=1`),
    select: (found) => found[0] ?? null,
  })
}

export function useSnapshots(id: number) {
  return useInfiniteQuery({
    queryKey: [...TABLES_KEY, id, 'snapshots'],
    queryFn: ({ pageParam }) =>
      api.get<SnapshotPage>(`/tables/${id}/snapshots?limit=${PAGE}&offset=${pageParam}`),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.length * PAGE
      return loaded < last.total ? loaded : undefined
    },
  })
}

/** One version, with what its writer recorded. */
export function useVersion(id: number, version: string) {
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'version', version],
    queryFn: () => api.get<SnapshotDetails>(`/tables/${id}/snapshots/${version}`),
  })
}

/** The newest versions, to choose one of. */
export function useVersions(id: number) {
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'versions'],
    queryFn: () => api.get<SnapshotPage>(`/tables/${id}/snapshots?limit=${MOST}&offset=0`),
  })
}

/** Reads every snapshot, also those that the page has not loaded, and the branches and tags. */
export function useWholeHistory(id: number) {
  return async () => {
    const [snapshots, details] = await Promise.all([
      readAll(
        (offset) => api.get<SnapshotPage>(`/tables/${id}/snapshots?limit=${MOST}&offset=${offset}`),
        (page) => page.snapshots,
      ),
      api.get<TableDetails | null>(`/tables/${id}/details`),
    ])
    return { snapshots, refs: details?.refs ?? null }
  }
}

/** The totals of the versions that lead to the current one, oldest first. */
export function useTrend(id: number) {
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'trend'],
    queryFn: () => api.get<Trend>(`/tables/${id}/trend`),
  })
}
