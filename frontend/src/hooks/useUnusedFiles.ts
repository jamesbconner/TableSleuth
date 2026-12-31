import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'
import type { UnusedFiles } from '@/api/types'
import { useStart } from './useInspection'
import { TABLES_KEY } from './useLibrary'

/** What was found last, or null, and looking again. It is loaded again when a task ends. */
export function useUnusedFiles(id: number) {
  const address = `/tables/${id}/unused-files`
  const found = useQuery({
    queryKey: [...TABLES_KEY, id, 'unused'],
    queryFn: () => api.get<UnusedFiles | null>(address),
  })
  return { found, start: useStart(address) }
}
