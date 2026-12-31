import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { api } from '@/api/client'
import type { FilesOfSnapshot } from '@/api/types'
import { useStart } from './useInspection'
import { TABLES_KEY } from './useLibrary'

export const FILES_PAGE = 50

/** The part of the address that says which files to show. */
const NAMES = ['content', 'partition', 'search', 'min_bytes', 'max_bytes', 'sort', 'descending']

/** Reads and changes which files are shown. All of it is in the address, to be bookmarked. */
export function useFileSearch() {
  const [params, setParams] = useSearchParams()

  /** Sets some parts, or removes them when empty. Goes back to the first page. */
  function change(changes: Record<string, string>) {
    setParams(
      (before) => {
        const after = new URLSearchParams(before)
        after.delete('page')
        for (const [name, value] of Object.entries(changes)) {
          if (value) after.set(name, value)
          else after.delete(name)
        }
        return after
      },
      { replace: true },
    )
  }

  const page = Math.max(1, Math.floor(Number(params.get('page'))) || 1)
  return { params, page, version: params.get('version') ?? 'current', change }
}

export function useFiles(id: number, version: string, params: URLSearchParams, page: number) {
  const query = new URLSearchParams([...params].filter(([name]) => NAMES.includes(name)))
  query.set('limit', `${FILES_PAGE}`)
  query.set('offset', `${(page - 1) * FILES_PAGE}`)
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'files', version, query.toString()],
    queryFn: () =>
      api.get<FilesOfSnapshot>(
        `/tables/${id}/snapshots/${encodeURIComponent(version)}/files?${query}`,
      ),
    // Keeps the last page on the screen while the next one loads, but never another version's.
    placeholderData: (previous, last) => (last?.queryKey[3] === version ? previous : undefined),
  })
}

export function useListFiles(id: number, version: string) {
  return useStart(`/tables/${id}/snapshots/${version}/files`)
}
