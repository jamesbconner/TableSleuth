import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { Limit } from '@/api/types'

const LIMITS_KEY = ['limits']

export function useLimits() {
  return useQuery({
    queryKey: LIMITS_KEY,
    queryFn: () => api.get<Limit[]>('/limits'),
    // Loading them again would not reach the form, which holds what the user is typing.
    refetchOnWindowFocus: false,
  })
}

/** Replaces all limits. */
export function useSaveLimits() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (limits: Record<string, number[]>) => api.put<Limit[]>('/limits', { limits }),
    onSuccess: (limits) => queryClient.setQueryData(LIMITS_KEY, limits),
  })
}
