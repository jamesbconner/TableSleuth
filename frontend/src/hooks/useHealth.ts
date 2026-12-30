import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'

interface Health {
  status: string
}

/** Checks that the API answers, and keeps checking so the page recovers by itself. */
export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: () => api.get<Health>('/health'),
    refetchInterval: 10_000,
    retry: false,
  })
}
