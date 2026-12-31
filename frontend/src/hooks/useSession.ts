import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { api, ApiError } from '@/api/client'
import type { Session } from '@/api/types'

const SESSION_KEY = ['session']

/** Shows the sign-in page, and forgets everything that was loaded. */
function forget(queryClient: QueryClient) {
  queryClient.setQueryData<Session>(SESSION_KEY, { signed_in: false })
  queryClient.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== SESSION_KEY[0] })
}

/** For any failed request: the session has ended when the API no longer knows this browser. */
export function forgetIfSignedOut(queryClient: QueryClient, error: Error) {
  if (error instanceof ApiError && error.status === 401) forget(queryClient)
}

export function useSession() {
  return useQuery({
    queryKey: SESSION_KEY,
    queryFn: () => api.get<Session>('/session'),
    staleTime: Infinity,
    // The pages explain best why the API can't be reached.
    retry: false,
  })
}

export function useSignIn() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (password: string) => api.post<void>('/session', { password }),
    onSuccess: () => queryClient.setQueryData<Session>(SESSION_KEY, { signed_in: true }),
  })
}

export function useSignOut() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.delete('/session'),
    onSuccess: () => forget(queryClient),
  })
}
