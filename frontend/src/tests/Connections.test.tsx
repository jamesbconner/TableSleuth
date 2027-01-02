import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router'
import { afterAll, afterEach, beforeAll, expect, test } from 'vitest'
import { Connections } from '@/components/Connections'
import { ConnectionSummary } from '@/components/ConnectionSummary'

const server = setupServer(
  http.get('/api/local-folders', () => HttpResponse.json({ state: 'not_set_up', error: null })),
)

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function show(content = <Connections />) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{content}</MemoryRouter>
    </QueryClientProvider>,
  )
}

/** Shows the line of the dashboard instead. */
function showSummary() {
  show(<ConnectionSummary />)
  return within(screen.getByRole('region', { name: 'Connections' }))
}

function row(name: string) {
  return within(screen.getByText(name).closest('div')!)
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
  expect(row('Credentials').getByText('Expired')).toBeInTheDocument()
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

test('catalogs are grouped by where they are, and then by kind', async () => {
  server.use(
    http.get('/api/aws', () => HttpResponse.json({ state: 'ok', error: null })),
    http.get('/api/catalogs', () =>
      HttpResponse.json([
        { name: 'a', kind: 's3tables' },
        { name: 'b', kind: 'sqlite' },
        { name: 'c', kind: 'glue' },
        { name: 'd', kind: 'rest' },
        { name: 'e', kind: 'glue' },
      ]),
    ),
    // Each has as many as its place in the alphabet, which shows that none are mixed up.
    http.get('/api/catalogs/:name/namespaces', ({ params }) =>
      HttpResponse.json(
        Array.from({ length: 'abcde'.indexOf(`${params.name as string}`) }, () => ['n']),
      ),
    ),
  )
  show()
  await screen.findByText('Connected, 4 namespaces')
  await waitFor(() => expect(screen.queryByText('Checking…')).not.toBeInTheDocument())
  const groups = screen
    .getAllByRole('heading', { level: 3 })
    .map(({ textContent, parentElement }) => [
      textContent,
      ...[...parentElement!.querySelectorAll('dl > div')].map((each) =>
        [...each.children]
          .slice(0, 2)
          .map(({ textContent: text }) => text)
          .join(': '),
      ),
    ])
  expect(groups).toEqual([
    [
      'AWS',
      'Credentials: Connected',
      'Catalog: c Type: AWS Glue: Connected, 2 namespaces',
      'Catalog: e Type: AWS Glue: Connected, 4 namespaces',
      'Catalog: a Type: S3 Tables: Connected, 0 namespaces',
    ],
    [
      'Local',
      'Tables folder: Nothing in it',
      'Catalog: b Type: SQLite file: Connected, 1 namespace',
    ],
    ['REST', 'Catalog: d Type: REST: Connected, 3 namespaces'],
  ])
})

test('explains how to start when nothing is set up', async () => {
  server.use(
    http.get('/api/aws', () => HttpResponse.json({ state: 'not_set_up', error: null })),
    http.get('/api/catalogs', () => HttpResponse.json([])),
  )
  show()
  expect(await screen.findByText('Not set up')).toBeInTheDocument()
  expect(await screen.findByText('Nothing in it')).toBeInTheDocument()
  expect(await screen.findByText(/No catalogs yet/)).toBeInTheDocument()
  expect(screen.queryByRole('region', { name: 'REST' })).not.toBeInTheDocument()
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

test('the dashboard sums up the connections, and leads to the details', async () => {
  server.use(
    http.get('/api/aws', () => HttpResponse.json({ state: 'ok', error: null })),
    http.get('/api/local-folders', () =>
      HttpResponse.json({ state: 'failed', error: 'The folder can’t be read' }),
    ),
    http.get('/api/catalogs', () =>
      HttpResponse.json([
        { name: 'lake', kind: 'glue' },
        { name: 'other', kind: 'rest' },
      ]),
    ),
    http.get('/api/catalogs/lake/namespaces', () => HttpResponse.json([['a']])),
    http.get('/api/catalogs/other/namespaces', fail('Not reachable')),
  )
  const line = showSummary()
  expect(line.getByText('Checking…')).toBeInTheDocument()
  expect(await line.findByText('Connected, 1 catalog')).toBeInTheDocument()
  expect(await line.findByText('other: Not reachable')).toBeInTheDocument()
  expect(line.getAllByRole('listitem').map((each) => each.textContent)).toEqual([
    'AWS Connected, 1 catalog',
    'Local The folder can’t be read',
    'REST other: Not reachable',
  ])
  expect(line.queryByText('Checking…')).not.toBeInTheDocument()
  expect(line.getByRole('link')).toHaveAttribute('href', '/status')
})

test('the dashboard says when there are no connections, or the catalog file is wrong', async () => {
  server.use(
    http.get('/api/aws', () => HttpResponse.json({ state: 'not_set_up', error: null })),
    http.get('/api/catalogs', () => HttpResponse.json([])),
  )
  expect(await showSummary().findByText('None set up yet')).toBeInTheDocument()
  cleanup()
  server.use(http.get('/api/catalogs', fail('The catalog file has a mistake near line 3')))
  expect(await showSummary().findByText(/mistake near line 3/)).toBeInTheDocument()
  expect(screen.queryByText('None set up yet')).not.toBeInTheDocument()
})
