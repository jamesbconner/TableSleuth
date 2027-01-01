import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { expect, test } from 'vitest'
import { Layout } from '@/components/Layout'
import { PageHeading } from '@/components/ui/PageHeading'
import { ThemeProvider } from '@/stores/theme'

test('every page leads to the project and the API', () => {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false } } })
  const router = createMemoryRouter([
    { element: <Layout />, children: [{ index: true, element: null }] },
  ])
  render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <RouterProvider router={router} />
      </ThemeProvider>
    </QueryClientProvider>,
  )
  const links = {
    'TableSleuth on GitHub': 'https://github.com/jamesbconner/TableSleuth',
    'TableSleuth.com': 'https://tablesleuth.com',
    'API documentation': '/api/docs',
  }
  for (const [name, address] of Object.entries(links)) {
    const link = screen.getByRole('link', { name })
    expect(link).toHaveAttribute('href', address)
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  }
})

test('the keyboard can skip the navigation, and the page has its own title', () => {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false } } })
  const page = <PageHeading title="Tables">Tables</PageHeading>
  const router = createMemoryRouter([
    { element: <Layout />, children: [{ index: true, element: page }] },
  ])
  render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <RouterProvider router={router} />
      </ThemeProvider>
    </QueryClientProvider>,
  )
  const skip = screen.getByRole('button', { name: 'Skip to the page' })
  // The first stop of all.
  expect(document.querySelector('a, button, input')).toBe(skip)
  fireEvent.click(skip)
  expect(screen.getByRole('main')).toHaveFocus()
  expect(document.title).toBe('Tables · TableSleuth')
})
