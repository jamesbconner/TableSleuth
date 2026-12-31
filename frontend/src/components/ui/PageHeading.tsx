import clsx from 'clsx'
import { useEffect, type ReactNode } from 'react'

interface Props {
  children: ReactNode
  /** What the browser calls the page, when that differs from the heading. */
  title: string
  className?: string
}

/** The one heading of a page. It also names the browser's tab, its history and its bookmarks. */
export function PageHeading({ children, title, className }: Props) {
  useEffect(() => {
    document.title = `${title} · TableSleuth`
  }, [title])
  return (
    <h1 className={clsx('text-xl font-semibold text-gray-900 dark:text-gray-100', className)}>
      {children}
    </h1>
  )
}
