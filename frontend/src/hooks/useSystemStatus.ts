import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { SystemStatus } from '@/api/types'

/** The state of every service, checked repeatedly so the page recovers by itself. */
export function useSystemStatus() {
  return useQuery({
    queryKey: ['status'],
    queryFn: () => api.get<SystemStatus>('/status'),
    refetchInterval: 10_000,
    retry: false,
  })
}
