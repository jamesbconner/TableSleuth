import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router'
import { afterAll, afterEach, beforeAll, expect, test } from 'vitest'
import { Connections } from '@/components/Connections'

const server = setupServer()

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Connections />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function row(name: string) {
  return within(screen.getByText(name).parentElement!)
}

function fail(reason: string) {
  return () => HttpResponse.json({ detail: reason }, { status: 502 })
}

test('shows each catalog by itself, and checks again on request', async () => {
  let release = () => {}
  const slow = new Promise<void>((resolve) => (release = resolve))
  server.use(
    http.get('/api/aws', () => HttpResponse.json({ state: 'failed', error: 'Expired' })),
    http.get('/api/catalogs', () =>
      HttpResponse.json([
        { name: 'my lake', kind: 'glue' },
        { name: 'files', kind: 'sqlite' },
        { name: 'slow', kind: 'rest' },
      ]),
    ),
    http.get('/api/catalogs/my%20lake/namespaces', fail('No permission')),
    http.get('/api/catalogs/files/namespaces', () => HttpResponse.json([['dev']])),
    http.get('/api/catalogs/slow/namespaces', async () => {
      await slow
      return HttpResponse.json([['a'], ['b']])
    }),
  )
  show()

  expect(await screen.findByText('No permission')).toBeInTheDocument()
  expect(await screen.findByText('Connected, 1 namespace')).toBeInTheDocument()
  expect(row('AWS').getByText('Expired')).toBeInTheDocument()
  expect(row('slow').getByText('Checking…')).toBeInTheDocument()
  const button = screen.getByRole('button', { name: 'Check again' })
  expect(button).toBeDisabled()
  release()
  expect(await screen.findByText('Connected, 2 namespaces')).toBeInTheDocument()

  server.use(http.get('/api/aws', () => HttpResponse.json({ state: 'ok', error: null })))
  fireEvent.click(button)
  expect(await screen.findByText('Connected')).toBeInTheDocument()
  expect(screen.queryByText('Expired')).not.toBeInTheDocument()
})

test('leads to the tables of each namespace, and shortens a long list', async () => {
  const many = Array.from({ length: 12 }, (_, index) => [`n${index}`])
  server.use(
    http.get('/api/aws', () => HttpResponse.json({ state: 'ok', error: null })),
    http.get('/api/catalogs', () =>
      HttpResponse.json([
        { name: 'my lake', kind: 'rest' },
        { name: 'big', kind: 'glue' },
      ]),
    ),
    http.get('/api/catalogs/my%20lake/namespaces', () => HttpResponse.json([['a.b']])),
    http.get('/api/catalogs/big/namespaces', () => HttpResponse.json(many)),
  )
  show()
  expect(await screen.findByRole('link', { name: 'a.b' })).toHaveAttribute(
    'href',
    '/tables/add?catalog=my+lake&namespace=a.b',
  )
  const big = within(await screen.findByRole('list', { name: 'Namespaces in big' }))
  expect(big.getAllByRole('link')).toHaveLength(11)
  expect(big.getByRole('link', { name: 'Show all 12' })).toHaveAttribute(
    'href',
    '/tables/add?catalog=big',
  )
})

test('explains how to start when nothing is set up', async () => {
  server.use(
    http.get('/api/aws', () => HttpResponse.json({ state: 'not_set_up', error: null })),
    http.get('/api/catalogs', () => HttpResponse.json([])),
  )
  show()
  expect(await screen.findByText('No credentials')).toBeInTheDocument()
  expect(await screen.findByText(/No catalogs yet/)).toBeInTheDocument()
})

test('reports a mistake in the catalog file', async () => {
  server.use(
    http.get('/api/aws', () => HttpResponse.json({ state: 'ok', error: null })),
    http.get('/api/catalogs', fail('The catalog file has a mistake near line 3')),
  )
  show()
  expect(await screen.findByText(/mistake near line 3/)).toBeInTheDocument()
  expect(screen.queryByText(/No catalogs yet/)).not.toBeInTheDocument()
})
