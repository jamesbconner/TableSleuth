import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { Snapshot, SpeedChoice, SpeedTest, Task } from '@/api/types'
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

const KINDS = [
  {
    name: 'read_column',
    label: 'Read a column',
    description: 'Reads one column.',
    has_condition: false,
    has_sql: false,
    answer: 'Rows',
  },
  {
    name: 'find_rows',
    label: 'Find rows',
    description: 'Reads matching rows.',
    has_condition: true,
    has_sql: false,
    answer: 'Rows found',
  },
  {
    name: 'own',
    label: 'Your own query',
    description: 'Runs your SELECT.',
    has_condition: false,
    has_sql: true,
    answer: 'Rows in the result',
  },
]

function snapshot(id: string, changes: Partial<Snapshot> = {}): Snapshot {
  return {
    snapshot_id: id,
    committed_at: '2026-12-30T12:00:00Z',
    operation: 'append',
    bytes: 100_000_000,
    stored_rows: 1000,
    rows: 990,
    deleted_rows: 10,
    in_table: true,
    is_current: false,
    ...changes,
  } as Snapshot
}

const SLOW = {
  times_ms: [900, 1000, 1200, 1100, 950],
  median_ms: 1000,
  files: 24,
  row_groups: 24,
  bytes: 5_000_000,
  requests: 48,
  answer: 990,
}
const FAST = { ...SLOW, times_ms: [400, 410, 390, 420, 400], median_ms: 400, files: 1, requests: 2 }

function result(changes: Partial<SpeedTest['results']> = {}, id = 1): SpeedTest {
  return {
    id,
    kind: 'find_rows',
    inputs: { column: 'id', comparison: '=', value: '5' },
    before: snapshot('1'),
    after: snapshot('2', { stored_rows: 990, deleted_rows: 0 }),
    results: { before: SLOW, after: FAST, same_answer: true, faster: 'after', ...changes },
    engine: 'DuckDB 2.0.1',
    created_at: '2026-12-30T12:00:00Z',
  }
}

let place: string
let choice: SpeedChoice
let ownQueries: boolean
let tests: SpeedTest[]
let tasks: Task[]
let sent: { search: string; body: unknown }[]

const server = setupServer(
  http.get('/api/tables/1', () =>
    HttpResponse.json({
      id: 1,
      name: 'orders',
      source: { kind: 'path', path: place },
      report: { result: 'readable', format: 'delta', problems: [], features: [], location: null },
      created_at: '2026-12-30T12:00:00Z',
    }),
  ),
  http.get('/api/tasks', () => HttpResponse.json(tasks)),
  http.get('/api/tables/1/inspections', () => HttpResponse.json([])),
  http.get('/api/tables/1/speed-tests', () =>
    HttpResponse.json({ kinds: KINDS, own_queries: ownQueries, runs: [5, 10, 20], tests }),
  ),
  http.get('/api/tables/1/speed-tests/choice', () => HttpResponse.json(choice)),
  http.post('/api/tables/1/speed-tests', async ({ request }) => {
    sent.push({ search: new URL(request.url).search, body: await request.json() })
    tasks = [task()]
    return HttpResponse.json(tasks[0], { status: 202 })
  }),
)

function task(changes: Partial<Task> = {}): Task {
  return {
    id: 5,
    task_type: 'speed_test',
    table_id: 1,
    table_name: 'orders',
    arguments: { before: '1', after: '2', kind: 'read_column', column: 'id' },
    status: 'running',
    progress_current: 3,
    progress_total: 12,
    progress_message: 'Running the query',
    result_summary: null,
    created_at: '2026-12-30T12:00:00Z',
    completed_at: null,
    ...changes,
  }
}

beforeAll(() => server.listen())
beforeEach(() => {
  place = '/data/orders'
  ownQueries = false
  choice = {
    before: snapshot('1'),
    after: snapshot('2'),
    columns: [
      { name: 'id', type: 'long' },
      { name: 'city', type: 'string' },
    ],
  }
  tests = []
  tasks = []
  sent = []
})
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function open(query = '?before=1&after=2') {
  const router = createMemoryRouter([{ path: '/tables/:id/:section?', element: <TableDetail /> }], {
    initialEntries: [`/tables/1/speed${query}`],
  })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

test('a test is started, followed and shown', async () => {
  open()
  fireEvent.change(await screen.findByLabelText('Column'), { target: { value: 'city' } })
  expect(screen.queryByLabelText('Value')).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Run the test' }))
  expect(await screen.findByText(/Running the query/)).toHaveTextContent('(3 of 12)')
  expect(sent).toEqual([
    { search: '?before=1&after=2', body: { kind: 'read_column', column: 'city', runs: 5 } },
  ])

  tests = [result()]
  tasks = [task({ status: 'completed' })]
  updates.changed()
  const card = within(await screen.findByRole('article', { name: 'Find rows: id = 5' }))
  expect(card.getByText('After is about 2.5 times as fast')).toBeInTheDocument()
  expect(
    card.getByText('It has fewer files, fewer requests and fewer deletes to read.'),
  ).toBeInTheDocument()
  expect(card.getByRole('row', { name: 'Middle time 1 s 400 ms' })).toBeInTheDocument()
  expect(card.getByRole('row', { name: 'Files read 24 1' })).toBeInTheDocument()
  expect(card.getByRole('row', { name: 'Rows found 990 990' })).toBeInTheDocument()
  expect(card.getByText('900 ms to 1.2 s')).toBeInTheDocument()
  expect(card.queryByText(/different results/)).not.toBeInTheDocument()
})

test('a condition is sent with its value', async () => {
  open()
  fireEvent.change(await screen.findByLabelText('Test'), { target: { value: 'find_rows' } })
  fireEvent.change(screen.getByLabelText('Comparison'), { target: { value: '>=' } })
  fireEvent.change(screen.getByLabelText('Value'), { target: { value: '7' } })
  fireEvent.change(screen.getByLabelText('Runs'), { target: { value: '20' } })
  expect(screen.getByText(/Each version is read 21 times/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Run the test' }))
  await waitFor(() => expect(sent).toHaveLength(1))
  expect(sent[0].body).toEqual({
    kind: 'find_rows',
    column: 'id',
    runs: 20,
    comparison: '>=',
    value: '7',
  })
})

test('a query of your own is sent without a column', async () => {
  ownQueries = true
  open()
  fireEvent.change(await screen.findByLabelText('Test'), { target: { value: 'own' } })
  expect(screen.queryByLabelText('Column')).not.toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'turn on the SQL page' })).not.toBeInTheDocument()
  const query = screen.getByLabelText('Query')
  expect(query).toHaveValue('SELECT *\nFROM this_table\nLIMIT 1000')
  fireEvent.change(query, { target: { value: 'SELECT max(id) FROM this_table' } })
  fireEvent.keyDown(query, { key: 'Enter', ctrlKey: true })
  await waitFor(() => expect(sent).toHaveLength(1))
  expect(sent[0].body).toEqual({ kind: 'own', sql: 'SELECT max(id) FROM this_table', runs: 5 })
})

test('without the SQL page there are no queries of your own, but earlier ones are shown', async () => {
  tests = [
    {
      ...result({ same_answer: false }),
      kind: 'own',
      inputs: { column: null, comparison: null, value: null, sql: 'SELECT avg(x) FROM this_table' },
    },
  ]
  open()
  const choices = within(await screen.findByLabelText('Test')).getAllByRole('option')
  expect(choices.map((each) => each.textContent)).toEqual(['Read a column', 'Find rows'])
  expect(screen.getByRole('link', { name: 'turn on the SQL page' })).toHaveAttribute('href', '/sql')
  const card = within(
    screen.getByRole('article', { name: 'Your own query: SELECT avg(x) FROM this_table' }),
  )
  expect(card.getByText(/It can also be rounding/)).toBeInTheDocument()
  expect(card.getByRole('row', { name: 'Rows in the result 990 990' })).toBeInTheDocument()
})

test('overlapping times and different results are said', async () => {
  tests = [result({ faster: null, same_answer: false })]
  open()
  expect(await screen.findByText(/No clear difference/)).toBeInTheDocument()
  expect(screen.getByText(/gave different results/)).toBeInTheDocument()
  expect(screen.queryByText(/to read\.$/)).not.toBeInTheDocument()
})

test('does not make up a reason', async () => {
  tests = [{ ...result({ after: { ...SLOW, times_ms: [1], median_ms: 1 } }), after: snapshot('2') }]
  open()
  expect(await screen.findByText('Nothing that was counted explains it.')).toBeInTheDocument()
})

test('asks before the files are read many times from S3', async () => {
  place = 's3://lake/orders'
  open()
  fireEvent.change(await screen.findByLabelText('Runs'), { target: { value: '10' } })
  fireEvent.click(await screen.findByRole('button', { name: 'Run the test' }))
  expect(
    screen.getByText(/This reads up to 2.2 GB from S3. That is every file, 11 times/),
  ).toBeInTheDocument()
  expect(sent).toEqual([])
  fireEvent.click(screen.getByRole('button', { name: 'Read it' }))
  await waitFor(() => expect(sent).toHaveLength(1))
})

test('a version that is gone can not be tested', async () => {
  choice.before = snapshot('1', { in_table: false })
  tests = [result()]
  open()
  expect(await screen.findByText(/no longer has both versions/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Run the test' })).not.toBeInTheDocument()
  expect(screen.getByRole('article')).toBeInTheDocument()
})

test('a failed test says why', async () => {
  tasks = [task({ status: 'failed', progress_message: 'Stopped after 600 seconds' })]
  open()
  expect(await screen.findByText(/The test failed: Stopped after 600 seconds/)).toBeInTheDocument()
})

test('without two versions, earlier tests are shown with theirs', async () => {
  tests = [result()]
  open('')
  expect(await screen.findByRole('heading', { name: 'Earlier tests' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'in the history' })).toHaveAttribute(
    'href',
    '/tables/1/history',
  )
  const row = within(screen.getByRole('article', { name: 'Find rows: id = 5' }))
  expect(row.getByText('After is about 2.5 times as fast')).toBeVisible()
  expect(row.getByText(/^Before/, { selector: 'p' })).toHaveTextContent('Before 1, after 2')
  expect(row.getByText('Middle time')).not.toBeVisible()

  fireEvent.click(row.getByRole('heading'))
  expect(row.getByText('Middle time')).toBeVisible()
  expect(row.getByRole('link', { name: '1' })).toBeVisible()
  fireEvent.click(row.getByRole('heading'))
  expect(row.getByText('Middle time')).not.toBeVisible()
})

test('only the newest test of the chosen versions is open', async () => {
  tests = [result({}, 3), result({}, 2), { ...result(), before: snapshot('0') }]
  open()
  const newest = await screen.findByRole('region', { name: 'Which version is faster to read' })
  expect(within(newest).getByText('Middle time')).toBeVisible()
  for (const name of ['Earlier tests of these versions', 'Tests of other versions']) {
    const folded = within(screen.getByRole('region', { name }))
    expect(folded.getAllByRole('article')).toHaveLength(1)
    expect(folded.getByText('Middle time')).not.toBeVisible()
  }
})

test('all tests are saved, also those of other versions', async () => {
  tests = [result({}, 2), { ...result(), before: snapshot('0') }]
  open()
  const saved = catchSaved()
  fireEvent.click(await screen.findByRole('button', { name: 'Save as CSV' }))
  await waitFor(() => expect(saved).toHaveLength(1))
  expect(saved[0].name).toBe('orders-speed.csv')
  const lines = saved[0].text.split('\r\n').slice(1, -1)
  expect(lines.map((line) => line.split(',')[1])).toEqual(['2', '2', '1', '1'])
})
