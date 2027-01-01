import { useSearchParams } from 'react-router'
import { useLocalStorageState } from '@/hooks/useLocalStorage'
import { SORTS, type SortColumn, type Sorting } from '@/utils/sortTables'

const isColumn = (value: unknown): value is SortColumn => SORTS.some((each) => each === value)

/** How the tables are sorted: as the address says, or else as it was chosen last. */
export function useSorting() {
  const [params, setParams] = useSearchParams()
  const [saved, save] = useLocalStorageState<Sorting>('tables.sort', {
    column: 'name',
    descending: false,
  })
  const asked = params.get('sort')
  const sorting: Sorting = isColumn(asked)
    ? { column: asked, descending: params.get('descending') === 'true' }
    : isColumn(saved.column)
      ? saved
      : { column: 'name', descending: false }

  /** Sorts by a column, or the other way round if it is sorted by that already. */
  function sortBy(column: SortColumn) {
    // Numbers start with the largest, which is what one usually looks for.
    const first = ['rows', 'files', 'bytes', 'findings'].includes(column)
    const descending = column === sorting.column ? !sorting.descending : first
    save({ column, descending })
    setParams(
      (now) => {
        now.set('sort', column)
        if (descending) now.set('descending', 'true')
        else now.delete('descending')
        return now
      },
      { replace: true },
    )
  }

  return { sorting, sortBy }
}
