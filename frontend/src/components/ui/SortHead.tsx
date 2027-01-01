import clsx from 'clsx'

interface Props {
  /** Empty when the table is sorted by another column. */
  sorted?: 'ascending' | 'descending'
  onSort: () => void
  className?: string
  children: string
}

/** The heading of a column that sorts its table. */
export function SortHead({ sorted, onSort, className, children }: Props) {
  return (
    <th className={clsx('px-4 py-2 font-medium', className)} aria-sort={sorted}>
      <button
        type="button"
        className="rounded hover:text-gray-900 dark:hover:text-gray-100"
        onClick={onSort}
      >
        {children}
        <span aria-hidden>{sorted && (sorted === 'descending' ? ' ↓' : ' ↑')}</span>
      </button>
    </th>
  )
}
