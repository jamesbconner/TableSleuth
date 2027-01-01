import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { api } from '@/api/client'
import type { ParquetFile, ParquetFiles, ParquetFolder } from '@/api/types'

/** What the address says to open, and how. */
const NAMES = ['path', 'catalog', 'table', 'row_group']

/** The Parquet file or folder that the address names. */
export function useParquet() {
  const [params, setParams] = useSearchParams()
  const query = new URLSearchParams([...params].filter(([name]) => NAMES.includes(name)))
  const path = params.get('path') ?? ''
  const view = params.get('view') === 'folder' ? ('folder' as const) : undefined
  if (!view) query.set('deep', 'true')
  const { data, error } = useQuery({
    queryKey: ['parquet', path, query.toString()],
    queryFn: () => api.get<ParquetFile | ParquetFolder | ParquetFiles>(`/parquet?${query}`),
    enabled: path !== '',
    // Each time reads from the user's storage.
    staleTime: 60_000,
    retry: false,
    refetchOnWindowFocus: false,
    // Keeps the file on the screen while the columns of another row group load.
    placeholderData: (previous, last) => (last?.queryKey[1] === path ? previous : undefined),
  })

  function chooseGroup(group: string) {
    setParams(
      (before) => {
        const after = new URLSearchParams(before)
        if (group) after.set('row_group', group)
        else after.delete('row_group')
        return after
      },
      { replace: true },
    )
  }

  return {
    path,
    view,
    under: params.get('under') ?? '',
    group: params.get('row_group') ?? '',
    owner: { catalog: params.get('catalog') ?? '', table: params.get('table') ?? '' },
    found: data,
    error,
    chooseGroup,
  }
}
