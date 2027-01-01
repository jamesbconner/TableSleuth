import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '@/api/client'
import { listenForTaskUpdates } from '@/api/taskUpdates'
import type { Task, TaskDetail, TaskPage } from '@/api/types'

const TASK_LIMIT = 50
export const TASKS_PAGE = 25
export const TASKS_KEY = ['tasks']
const REFRESH_INTERVAL_MS = 250

export function isActive(task: Task): boolean {
  return task.status === 'pending' || task.status === 'running'
}

/**
 * Keeps every task query up to date. An update only says that something changed, so the state always
 * comes from the API: after a refresh, a lost connection or a missed update, the page is still right.
 */
export function useLiveTasks(): { live: boolean } {
  const queryClient = useQueryClient()
  const [live, setLive] = useState(false)

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined
    // Groups updates that arrive close together into one request.
    function refresh() {
      timer ??= setTimeout(() => {
        timer = undefined
        void queryClient.invalidateQueries({ queryKey: TASKS_KEY })
      }, REFRESH_INTERVAL_MS)
    }
    const stop = listenForTaskUpdates({
      onConnected: () => {
        setLive(true)
        refresh()
      },
      onDisconnected: () => setLive(false),
      onTaskChanged: refresh,
    })
    return () => {
      stop()
      clearTimeout(timer)
    }
  }, [queryClient])

  return { live }
}

/** The newest tasks. Without live updates it asks again every few seconds instead. */
export function useTasks(live: boolean) {
  return useQuery({
    queryKey: [...TASKS_KEY, 'list'],
    queryFn: () => api.get<Task[]>(`/tasks?limit=${TASK_LIMIT}`),
    refetchInterval: live ? false : 5_000,
  })
}

/** One page of the tasks with a status and of a type. Empty means all. */
export function useTaskSearch(live: boolean, page: number, status: string, type: string) {
  const query = new URLSearchParams({
    limit: `${TASKS_PAGE}`,
    offset: `${(page - 1) * TASKS_PAGE}`,
  })
  if (status) query.set('status', status)
  if (type) query.set('task_type', type)
  return useQuery({
    queryKey: [...TASKS_KEY, 'search', `${query}`],
    queryFn: () => api.get<TaskPage>(`/tasks/search?${query}`),
    refetchInterval: live ? false : 5_000,
    // So that the page doesn't jump while the next one loads.
    placeholderData: keepPreviousData,
  })
}

export function useTaskLog(id: number, live: boolean) {
  return useQuery({
    queryKey: [...TASKS_KEY, 'detail', id],
    queryFn: () => api.get<TaskDetail>(`/tasks/${id}`),
    refetchInterval: live ? false : 5_000,
    select: (task) => task.event_log,
  })
}

function useTaskChange(change: (id: number) => Promise<unknown>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: change,
    // Also after an error: a task that can't be cancelled has usually just finished.
    onSettled: () => queryClient.invalidateQueries({ queryKey: TASKS_KEY }),
  })
}

export function useCancelTask() {
  return useTaskChange((id) => api.post(`/tasks/${id}/cancel`))
}

export function useDeleteTask() {
  return useTaskChange((id) => api.delete(`/tasks/${id}`))
}

export function useStartTestTask() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<Task>('/tasks/test'),
    onSettled: () => queryClient.invalidateQueries({ queryKey: TASKS_KEY }),
  })
}
