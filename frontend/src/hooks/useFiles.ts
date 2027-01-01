import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { api } from '@/api/client'
import { readAll } from '@/api/readAll'
import type { FilesOfSnapshot } from '@/api/types'
import { useStart } from './useInspection'
import { TABLES_KEY } from './useLibrary'

export const FILES_PAGE = 50

/** The most that the server gives at once. */
const MOST = 10_000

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

function addressOf(
  id: number,
  version: string,
  params: URLSearchParams,
  limit: number,
  offset: number,
) {
  const query = new URLSearchParams([...params].filter(([name]) => NAMES.includes(name)))
  query.set('limit', `${limit}`)
  query.set('offset', `${offset}`)
  return `/tables/${id}/snapshots/${encodeURIComponent(version)}/files?${query}`
}

export function useFiles(id: number, version: string, params: URLSearchParams, page: number) {
  const address = addressOf(id, version, params, FILES_PAGE, (page - 1) * FILES_PAGE)
  return useQuery({
    queryKey: [...TABLES_KEY, id, 'files', version, address],
    queryFn: () => api.get<FilesOfSnapshot>(address),
    // Keeps the last page on the screen while the next one loads, but never another version's.
    placeholderData: (previous, last) => (last?.queryKey[3] === version ? previous : undefined),
  })
}

/** Reads every file that the filters let through, also those on other pages. */
export function useAllFiles(id: number, version: string, params: URLSearchParams) {
  return () =>
    readAll(
      async (offset) => {
        const address = addressOf(id, version, params, MOST, offset)
        const page = await api.get<FilesOfSnapshot>(address)
        // Without this, a list that was just dropped would look like a version without files.
        if (!page.stored) throw new Error('This list is no longer kept. List the files again')
        return page
      },
      (page) => page.files,
    )
}

export function useListFiles(id: number, version: string) {
  return useStart(`/tables/${id}/snapshots/${version}/files`)
}
