import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test } from 'vitest'
import type { Version3 as Result } from '@/api/types'
import { Version3 } from '@/components/Version3'

function engine(name: string, changes: Partial<Result['engines'][number]> = {}) {
  return {
    name,
    support: 'yes' as const,
    since: null,
    limits: [],
    here: [],
    may_have_written: false,
    source: 'https://example.com/docs',
    ...changes,
  }
}

let result: Result | null

const server = setupServer(http.get('/api/tables/1/version-3', () => HttpResponse.json(result)))

beforeAll(() => server.listen())
beforeEach(() => {
  result = {
    format_version: 2,
    position_deletes: 0,
    equality_deletes: 0,
    writers: [{ name: null, library: null, versions: 3, last_at: '2026-12-01T12:00:00Z' }],
    engines: [engine('Snowflake'), engine('Spark', { since: '4.1', limits: ['No sorting'] })],
    checked_on: '2026-12-31',
    command: 'ALTER TABLE lake.orders',
  }
})
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Version3 id={1} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

test('says what changes, and that there is no way back', async () => {
  show()
  expect(await screen.findByText('It can’t be undone')).toBeInTheDocument()
  expect(screen.getByText(/has no position deletes now/)).toBeInTheDocument()
  expect(screen.getByText('ALTER TABLE lake.orders')).toBeInTheDocument()
  expect(screen.getByRole('row', { name: /It doesn’t say Not named 3/ })).toBeInTheDocument()
  expect(screen.getByRole('row', { name: /Spark Yes From 4.1. No sorting./ })).toBeInTheDocument()
  expect(screen.getByText(/as read on 12\/31\/2026/)).toBeInTheDocument()
  // Nothing is made up about a table without these problems.
  expect(screen.queryByText(/may lose it/)).not.toBeInTheDocument()
  expect(screen.queryByText(/It has equality deletes/)).not.toBeInTheDocument()
})

test('warns about programs that use the table now', async () => {
  result!.engines = [
    engine('Snowflake'),
    engine('Athena', { support: 'no', may_have_written: true }),
    engine('Redshift', { support: 'partly', here: ['It doesn’t support the column tags'] }),
    engine('Firehose', { support: 'no' }),
  ]
  result!.position_deletes = 1500
  result!.equality_deletes = 2
  show()
  const warning = await screen.findByText(/Its history looks like/)
  expect(warning).toHaveTextContent('looks like Athena wrote to it, and it can’t use version 3')
  expect(warning).not.toHaveTextContent('Firehose')
  expect(screen.getByText('Redshift could not use this table')).toBeInTheDocument()
  expect(screen.getByText('It has equality deletes')).toBeInTheDocument()
  expect(screen.getByText(/The 1,500 position deletes/)).toBeInTheDocument()
  const table = screen.getAllByRole('table')[1]
  expect(within(table).getAllByRole('rowheader')[0]).toHaveTextContent('Athena')
})

test('says when deletes are not known', async () => {
  result!.position_deletes = null
  show()
  expect(await screen.findByText(/doesn’t say whether it has position deletes/)).toBeInTheDocument()
})

test('does not offer an upgrade twice', async () => {
  result!.format_version = 3
  show()
  expect(await screen.findByText(/already has version 3/)).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Who can use version 3' })).toBeInTheDocument()
  expect(screen.queryByText('It can’t be undone')).not.toBeInTheDocument()
  expect(screen.queryByText('ALTER TABLE lake.orders')).not.toBeInTheDocument()
})

test('needs an inspection', async () => {
  result = null
  show()
  expect(await screen.findByText(/Inspect the table first/)).toBeInTheDocument()
})
