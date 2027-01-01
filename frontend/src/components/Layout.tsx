import { Suspense, useRef } from 'react'
import { Outlet } from 'react-router'
import { NavBar } from './NavBar'

export function Layout() {
  const main = useRef<HTMLElement>(null)
  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gray-950 flex flex-col">
      {/* Shown when a keyboard reaches it. Not a link, because that would change the address. */}
      <button
        type="button"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2 focus:text-sm focus:text-gray-900"
        onClick={() => main.current?.focus()}
      >
        Skip to the page
      </button>
      <NavBar />
      <main
        ref={main}
        tabIndex={-1}
        className="outline-none flex-1 container mx-auto px-6 py-8 max-w-6xl"
      >
        <Suspense fallback={<p className="text-sm text-gray-600 dark:text-gray-400">Loading…</p>}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  )
}
