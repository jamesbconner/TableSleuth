import clsx from 'clsx'
import type { ReactNode } from 'react'
import { NavLink } from 'react-router'
import { useConsole } from '@/hooks/useConsole'
import { useSignOut } from '@/hooks/useSession'
import { ThemeToggle } from './ui/ThemeToggle'

const LINKS = [
  { to: '/', label: 'Dashboard' },
  { to: '/tables', label: 'Tables' },
  { to: '/findings', label: 'Findings' },
  { to: '/parquet', label: 'Parquet' },
  { to: '/sql', label: 'SQL' },
  { to: '/tasks', label: 'Tasks' },
  { to: '/status', label: 'Status' },
  { to: '/settings', label: 'Settings' },
]

/** A link that opens next to the application. Its label is also shown on hover. */
function IconLink({ href, label, children }: { href: string; label: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={label}
      title={label}
      className="rounded p-1.5 text-gray-400 transition-colors hover:bg-gray-800 hover:text-white dark:hover:bg-gray-700"
    >
      <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden className="h-4 w-4">
        {children}
      </svg>
    </a>
  )
}

export function NavBar() {
  const { data: sql } = useConsole()
  const signOut = useSignOut()
  // Off for most, and then there is nothing to see.
  const links = LINKS.filter(({ to }) => to !== '/sql' || sql?.enabled)
  return (
    <nav
      aria-label="Main"
      className="sticky top-0 z-40 bg-gray-900 dark:bg-gray-950 text-white px-6 py-3 flex items-center gap-4 sm:gap-6"
    >
      <a
        href="https://tablesleuth.com"
        target="_blank"
        rel="noopener noreferrer"
        title="TableSleuth.com"
        className="flex items-center gap-2 font-bold text-lg tracking-tight"
      >
        <img src="/favicon.svg" alt="" className="h-7 w-7" />
        <span className="sr-only sm:not-sr-only">TableSleuth</span>
      </a>
      <div className="flex min-w-0 flex-1 gap-4 overflow-x-auto">
        {links.map(({ to, label }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) =>
              clsx(
                'text-sm transition-colors',
                isActive ? 'text-white font-medium' : 'text-gray-400 hover:text-white',
              )
            }
          >
            {label}
          </NavLink>
        ))}
      </div>
      <div className="flex items-center gap-2">
        <button
          type="button"
          className="text-sm whitespace-nowrap text-gray-400 transition-colors hover:text-white"
          onClick={() => signOut.mutate()}
        >
          {signOut.isError ? 'Not signed out. Try again' : 'Sign out'}
        </button>
        <ThemeToggle />
        <IconLink href="/api/docs" label="API documentation">
          <path
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M12 7v14M12 7a4 4 0 0 0-4-4H2v15h7a3 3 0 0 1 3 3M12 7a4 4 0 0 1 4-4h6v15h-7a3 3 0 0 0-3 3"
          />
        </IconLink>
        <IconLink href="https://github.com/jamesbconner/TableSleuth" label="TableSleuth on GitHub">
          <path d="M12 .5C5.73.5.98 5.24.98 11.52c0 5.02 3.26 9.28 7.77 10.78.57.1.78-.25.78-.55 0-.27-.01-1.16-.02-2.1-3.16.69-3.83-1.34-3.83-1.34-.52-1.32-1.26-1.67-1.26-1.67-1.03-.7.08-.69.08-.69 1.14.08 1.74 1.17 1.74 1.17 1.01 1.73 2.65 1.23 3.3.94.1-.73.4-1.23.72-1.51-2.52-.29-5.17-1.26-5.17-5.6 0-1.24.44-2.25 1.17-3.04-.12-.29-.51-1.45.11-3.02 0 0 .96-.31 3.14 1.16a10.9 10.9 0 015.72 0c2.18-1.47 3.14-1.16 3.14-1.16.62 1.57.23 2.73.11 3.02.73.79 1.17 1.8 1.17 3.04 0 4.35-2.65 5.31-5.18 5.59.41.35.77 1.04.77 2.1 0 1.52-.01 2.74-.01 3.11 0 .3.2.66.79.55 4.5-1.5 7.76-5.76 7.76-10.78C23.02 5.24 18.27.5 12 .5z" />
        </IconLink>
      </div>
    </nav>
  )
}
