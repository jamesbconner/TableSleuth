import clsx from 'clsx'
import { NavLink } from 'react-router'

const TABS = [
  { path: '', label: 'Overview' },
  { path: '/findings', label: 'Findings' },
  { path: '/history', label: 'History' },
  { path: '/files', label: 'Files' },
  { path: '/schema', label: 'Schema' },
  { path: '/sample', label: 'Sample' },
  { path: '/profile', label: 'Profile' },
  { path: '/speed', label: 'Speed' },
  { path: '/unused', label: 'Unused files' },
]

/** The sections of a table's page. Each has its own address. */
export function TableTabs({ id }: { id: number }) {
  return (
    <nav
      aria-label="Sections of this table"
      className="mt-5 flex gap-5 overflow-x-auto overflow-y-hidden border-b"
    >
      {TABS.map(({ path, label }) => (
        <NavLink
          key={path}
          to={`/tables/${id}${path}`}
          end
          className={({ isActive }) =>
            clsx(
              '-mb-px border-b-2 px-1 py-2 text-sm font-medium',
              isActive
                ? 'border-[var(--color-ocean-500)] text-gray-900 dark:text-gray-100'
                : 'border-transparent text-gray-600 hover:text-gray-900 dark:text-gray-400 dark:hover:text-gray-100',
            )
          }
        >
          {label}
        </NavLink>
      ))}
    </nav>
  )
}
