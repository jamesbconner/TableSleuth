import clsx from 'clsx'
import { NavLink } from 'react-router'
import { useConsole } from '@/hooks/useConsole'
import { useSignOut } from '@/hooks/useSession'
import { ThemeToggle } from './ui/ThemeToggle'

const LINKS = [
  { to: '/', label: 'Dashboard' },
  { to: '/tables', label: 'Tables' },
  { to: '/parquet', label: 'Parquet' },
  { to: '/sql', label: 'SQL' },
  { to: '/tasks', label: 'Tasks' },
  { to: '/status', label: 'Status' },
]

export function NavBar() {
  const { data: sql } = useConsole()
  const signOut = useSignOut()
  // Off for most, and then there is nothing to see.
  const links = LINKS.filter(({ to }) => to !== '/sql' || sql?.enabled)
  return (
    <nav
      aria-label="Main"
      className="sticky top-0 z-40 bg-gray-900 dark:bg-gray-950 text-white px-6 py-3 flex items-center gap-6"
    >
      <span className="flex items-center gap-2 font-bold text-lg tracking-tight">
        <img src="/favicon.svg" alt="" className="h-7 w-7" />
        <span className="sr-only sm:not-sr-only">TableSleuth</span>
      </span>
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
      <button
        type="button"
        className="text-sm whitespace-nowrap text-gray-400 transition-colors hover:text-white"
        onClick={() => signOut.mutate()}
      >
        {signOut.isError ? 'Not signed out. Try again' : 'Sign out'}
      </button>
      <ThemeToggle />
    </nav>
  )
}
