import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '@/api/client'
import { listenForTaskUpdates } from '@/api/taskUpdates'

export interface Task {
  id: number
  task_type: string
  status: 'pending' | 'running' | 'completed' | 'failed' | 'cancelled'
  progress_current: number
  progress_total: number
  progress_message: string | null
  created_at: string
  completed_at: string | null
}

export interface TaskEvent {
  time: string
  level: 'info' | 'warning' | 'error'
  message: string
}

interface TaskDetail extends Task {
  event_log: TaskEvent[]
}

export const TASK_LIMIT = 50
const TASKS_KEY = ['tasks']
const REFRESH_INTERVAL_MS = 250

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
    onSettled: () => queryClient.invalidateQueries({ queryKey: [...TASKS_KEY, 'list'] }),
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
    onSettled: () => queryClient.invalidateQueries({ queryKey: [...TASKS_KEY, 'list'] }),
  })
}
