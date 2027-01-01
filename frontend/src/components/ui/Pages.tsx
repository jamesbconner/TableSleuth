import { useLocation } from 'react-router'
import { TextLink } from '@/components/ui/TextLink'
import { formatCount } from '@/utils/format'

function PageLink({ page, children }: { page: number; children: string }) {
  const { search } = useLocation()
  const params = new URLSearchParams(search)
  if (page > 1) params.set('page', `${page}`)
  else params.delete('page')
  return <TextLink to={{ search: `${params}` }}>{children}</TextLink>
}

/** Leads to the page before and after this one. The number of the page is in the address. */
export function Pages({ page, pages }: { page: number; pages: number }) {
  if (pages <= 1 && page <= 1) return null
  return (
    <nav
      aria-label="Pages"
      className="mt-3 flex justify-center gap-4 text-sm text-gray-600 dark:text-gray-400"
    >
      {/* A page can be past the end, when there is less than before. */}
      {page > 1 && <PageLink page={Math.min(page - 1, Math.max(pages, 1))}>Previous</PageLink>}
      <span>
        Page {formatCount(page)} of {formatCount(pages)}
      </span>
      {page < pages && <PageLink page={page + 1}>Next</PageLink>}
    </nav>
  )
}
