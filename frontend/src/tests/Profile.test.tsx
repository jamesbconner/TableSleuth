import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { ColumnProfile, LibraryTable, Task } from '@/api/types'
import ParquetFiles from '@/pages/ParquetFiles'
import TableDetail from '@/pages/TableDetail'
import { catchSaved } from './savedFiles'

const updates = vi.hoisted(() => ({ changed: () => {} }))
vi.mock('@/api/taskUpdates', () => ({
  listenForTaskUpdates: (on: { onConnected: () => void; onTaskChanged: () => void }) => {
    updates.changed = on.onTaskChanged
    on.onConnected()
    return () => {}
  },
}))

const FILE = {
  kind: 'file',
  path: 's3://lake/a.parquet',
  bytes: 1200,
  rows: 30,
  written_by: null,
  format_version: '2.6',
  footer_bytes: 200,
  names: ['id', 'city'],
  variants: [],
  row_groups: [],
  columns: [],
}

function profile(changes: Partial<ColumnProfile> = {}): ColumnProfile {
  return {
    name: 'amount',
    type: 'BIGINT',
    rows: 1000,
    nulls: 100,
    distinct: 300,
    distinct_is_exact: true,
    smallest: '1',
    largest: '40',
    not_finite: 0,
    average: 12.3456789,
    deviation: 2,
    quartiles: ['5', '12', '20'],
    shortest: null,
    longest: null,
    empty: null,
    bins: [
      { first: '1', last: '20', count: 899 },
      { first: '21', last: '40', count: 1 },
    ],
    top: [
      { value: '12', count: 450 },
      { value: '', count: 1 },
    ],
    read_at: '2026-12-30T12:00:00Z',
    ...changes,
  }
}

function task(changes: Partial<Task> = {}): Task {
  return {
    id: 5,
    task_type: 'profile',
    table_id: 1,
    table_name: 'orders',
    arguments: { snapshot_id: '7', columns: '["amount"]' },
    status: 'running',
    progress_current: 1,
    progress_total: 3,
    progress_message: 'Reading columns',
    result_summary: null,
    created_at: '2026-12-30T12:00:00Z',
    completed_at: null,
    ...changes,
  }
}

let place: string
let bytes: number | null
let inTable: boolean
let names: string[]
let profiles: ColumnProfile[]
let tasks: Task[]
let sent: { address: string; body: unknown }[]

const server = setupServer(
  http.get('/api/tables/1', () =>
    HttpResponse.json({
      id: 1,
      name: 'orders',
      source: { kind: 'path', path: place },
      report: { result: 'readable', format: 'delta', problems: [], features: [], location: null },
      created_at: '2026-12-30T12:00:00Z',
    } as unknown as LibraryTable),
  ),
  http.get('/api/tasks', () => HttpResponse.json(tasks)),
  http.get('/api/tables/1/inspections', () => HttpResponse.json([])),
  http.get('/api/tables/1/snapshots/:version/files', () =>
    HttpResponse.json({
      snapshot: {
        snapshot_id: '7',
        committed_at: '2026-12-30T12:00:00Z',
        is_current: true,
        in_table: inTable,
        bytes,
      },
      stored: true,
      contents: {},
      total: 0,
      bytes: 0,
      files: [],
    }),
  ),
  http.get('/api/tables/1/snapshots/7/profiles', () =>
    HttpResponse.json({ columns: names.map((name) => ({ name, type: 'long' })), profiles }),
  ),
  http.get('/api/parquet', () => HttpResponse.json(FILE)),
  http.get('/api/parquet/profiles', () => HttpResponse.json({ columns: [], profiles })),
  http.post(/\/api\/.*\/profiles/, async ({ request }) => {
    const { pathname, search } = new URL(request.url)
    sent.push({ address: pathname + search, body: await request.json() })
    tasks = pathname.includes('/parquet/')
      ? [task({ task_type: 'profile_file', table_id: null, arguments: { path: FILE.path } })]
      : [task()]
    return HttpResponse.json(tasks[0], { status: 202 })
  }),
)

beforeAll(() => server.listen())
beforeEach(() => {
  place = '/data/orders'
  bytes = 5_000_000_000
  inTable = true
  names = ['amount', 'city']
  profiles = []
  tasks = []
  sent = []
})
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function open(address: string) {
  const router = createMemoryRouter(
    [
      { path: '/tables/:id/:section?', element: <TableDetail /> },
      { path: '/parquet', element: <ParquetFiles /> },
    ],
    { initialEntries: [address] },
  )
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

test('chosen columns are profiled, and shown when the task ends', async () => {
  open('/tables/1/profile')
  const button = await screen.findByRole('button', { name: 'Profile the column' })
  expect(button).toBeDisabled()
  fireEvent.click(screen.getByRole('checkbox', { name: /amount/ }))
  fireEvent.click(button)
  expect(await screen.findByText(/Reading columns/)).toHaveTextContent('(1 of 3)')
  expect(sent).toEqual([
    { address: '/api/tables/1/snapshots/7/profiles', body: { columns: ['amount'] } },
  ])

  profiles = [profile()]
  tasks = [task({ status: 'completed' })]
  updates.changed()
  const card = within(await screen.findByRole('article', { name: 'amount' }))
  expect(card.getByText('100 (10%)')).toBeInTheDocument()
  expect(card.getByText('300')).toBeInTheDocument()
  expect(card.getByText('12.3457')).toBeInTheDocument()
  // Of the values that are there, without the nulls.
  expect(card.getByText('50%')).toBeInTheDocument()
  expect(card.getByText('empty text')).toBeInTheDocument()
  expect(card.getByRole('row', { name: '21 to 40 1' })).toBeInTheDocument()
})

test('says what is an estimate and what is missing', async () => {
  profiles = [
    profile({ name: 'code', distinct: 29_000, distinct_is_exact: false, top: null, bins: null }),
    profile({ name: 'key', top: [{ value: 'a', count: 1 }] }),
    profile({ name: 'list', distinct: null, smallest: null, quartiles: null, top: null }),
  ]
  open('/tables/1/profile')
  const code = await screen.findByRole('article', { name: 'code' })
  expect(code).toHaveTextContent('about 29,000')
  expect(code).toHaveTextContent('about 12')
  expect(code).toHaveTextContent('too many different values')
  expect(screen.getByRole('article', { name: 'key' })).toHaveTextContent(
    'Every value is there only once',
  )
  const list = screen.getByRole('article', { name: 'list' })
  expect(list).toHaveTextContent('Only nulls are counted')
  expect(list).not.toHaveTextContent('Different values')
})

test.each([
  ['s3://lake/orders', 5_000_000_000, 'This reads up to 5 GB'],
  ['s3://lake/orders', null, 'This reads a table of unknown size'],
])('asks before a large download from %s with %s bytes', async (path, size, question) => {
  place = path
  bytes = size
  open('/tables/1/profile')
  fireEvent.click(await screen.findByRole('checkbox', { name: /amount/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Profile the column' }))
  expect(screen.getByText(new RegExp(question))).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Don’t read' }))
  expect(sent).toEqual([])

  fireEvent.click(screen.getByRole('button', { name: 'Profile the column' }))
  fireEvent.click(screen.getByRole('button', { name: 'Read it' }))
  await waitFor(() => expect(sent).toHaveLength(1))
})

test('no more than 20 columns at once', async () => {
  names = Array.from({ length: 22 }, (_, index) => `c${index}`)
  open('/tables/1/profile')
  await screen.findByRole('checkbox', { name: /c21/ })
  for (const box of screen.getAllByRole('checkbox').slice(0, 20)) fireEvent.click(box)
  expect(screen.getByRole('checkbox', { name: /c21/ })).toBeDisabled()
  expect(screen.getByRole('checkbox', { name: /c0/ })).toBeEnabled()
  expect(screen.getByRole('button', { name: 'Profile 20 columns' })).toBeEnabled()
})

test('a version that is gone can not be profiled', async () => {
  inTable = false
  open('/tables/1/profile')
  expect(await screen.findByText(/no longer has this version/)).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
})

test('a failed profile says why', async () => {
  tasks = [task({ status: 'failed', progress_message: 'Stopped after 600 seconds' })]
  open('/tables/1/profile')
  expect(await screen.findByText(/Stopped after 600 seconds/)).toBeInTheDocument()
})

test('columns of a Parquet file are read with its catalog', async () => {
  open(`/parquet?path=${encodeURIComponent(FILE.path)}&catalog=glue`)
  fireEvent.click(await screen.findByRole('checkbox', { name: 'city' }))
  fireEvent.click(screen.getByRole('button', { name: 'Profile the column' }))
  await waitFor(() => expect(sent).toHaveLength(1))
  expect(sent[0].address).toContain('catalog=glue')
  expect(sent[0].body).toEqual({ columns: ['city'] })
})

test('numbers have no digits that are not known', async () => {
  profiles = [
    profile({
      type: 'DOUBLE',
      average: 1_234_567.891,
      quartiles: ['4.999925974723249', '1234567.8', '2e7'],
    }),
  ]
  open('/tables/1/profile')
  const card = await screen.findByRole('article', { name: 'amount' })
  expect(card).toHaveTextContent('Average1,234,568')
  expect(card).toHaveTextContent('about 5Half are belowabout 1,235,00075%')
})

test.each([
  ['/tables/1/profile', 'orders-profile-7.csv', 'orders,7,amount,'],
  [
    `/parquet?path=${encodeURIComponent(FILE.path)}`,
    'a.parquet-profile.csv',
    's3://lake/a.parquet,,amount,',
  ],
])('profiles can be saved: %s', async (address, name, start) => {
  profiles = [profile()]
  open(address)
  const saved = catchSaved()
  fireEvent.click(await screen.findByRole('button', { name: 'Save as CSV' }))
  await waitFor(() => expect(saved).toHaveLength(1))
  expect(saved[0].name).toBe(name)
  expect(saved[0].text.split('\r\n')[1].startsWith(start)).toBe(true)
})

test.each(['/tables/1/profile', `/parquet?path=${encodeURIComponent(FILE.path)}`])(
  'columns that were profiled earlier are folded: %s',
  async (address) => {
    const now = '2026-12-31T12:00:00Z'
    profiles = [
      profile({ name: 'amount', read_at: now }),
      profile({ name: 'city', nulls: 0, distinct: 1, read_at: '2026-12-29T12:00:00Z' }),
      profile({ name: 'code', distinct_is_exact: false, read_at: '2026-12-30T12:00:00Z' }),
      profile({ name: 'key', read_at: now }),
    ]
    open(address)
    const earlier = within(await screen.findByRole('region', { name: 'Profiled earlier' }))
    const names = (cards: HTMLElement[]) => cards.map((each) => each.ariaLabel)
    const folded = earlier.getAllByRole('article')
    // The newest of them first.
    expect(names(folded)).toEqual(['code', 'city'])
    expect(names(screen.getAllByRole('article'))).toEqual(['amount', 'key', 'code', 'city'])
    const isOpen = screen.getByRole('article', { name: 'key' })
    expect(within(isOpen).getByText('Average')).toBeVisible()

    expect(folded[0]).toHaveTextContent('BIGINT · 1,000 rows · 100 nulls · about 300 different')
    expect(folded[1]).toHaveTextContent('no nulls · 1 value')
    expect(within(folded[0]).getByText('Average')).not.toBeVisible()
    fireEvent.click(within(folded[0]).getByText('code'))
    expect(within(folded[0]).getByText('Average')).toBeVisible()
  },
)

test('nothing is called earlier when all columns were read together', async () => {
  profiles = [profile(), profile({ name: 'city' })]
  open('/tables/1/profile')
  expect(await screen.findAllByRole('article')).toHaveLength(2)
  expect(screen.queryByText('Profiled earlier')).not.toBeInTheDocument()
})
