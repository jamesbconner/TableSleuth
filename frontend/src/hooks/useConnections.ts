import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { AwsStatus, Catalog } from '@/api/types'

// Every check calls the user's catalogs, so it only runs when the page opens or on request.
const ONCE = { staleTime: 60_000, retry: false, refetchOnWindowFocus: false } as const

/** AWS and every catalog, each checked by itself so that a slow one doesn't hold up the others. */
export function useConnections() {
  const queryClient = useQueryClient()
  const aws = useQuery({
    queryKey: ['connections', 'aws'],
    queryFn: () => api.get<AwsStatus>('/aws'),
    ...ONCE,
  })
  const catalogs = useQuery({
    queryKey: ['connections', 'catalogs'],
    queryFn: () => api.get<Catalog[]>('/catalogs'),
    ...ONCE,
  })
  const namespaces = useQueries({
    queries: (catalogs.data ?? []).map(({ name }) => ({
      queryKey: ['connections', 'namespaces', name],
      queryFn: () => api.get<string[][]>(`/catalogs/${encodeURIComponent(name)}/namespaces`),
      ...ONCE,
    })),
  })

  return {
    aws,
    catalogs,
    namespaces,
    isChecking: [aws, catalogs, ...namespaces].some((query) => query.isFetching),
    checkAgain: () => queryClient.invalidateQueries({ queryKey: ['connections'] }),
  }
}
