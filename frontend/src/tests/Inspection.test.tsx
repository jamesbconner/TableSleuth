import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { Inspection, LibraryTable, Snapshot, Task } from '@/api/types'
import TableDetail from '@/pages/TableDetail'
import { catchSaved } from './savedFiles'

/** Lets a test say that a task has changed. */
class FakeSocket {
  static last: FakeSocket
  onopen?: () => void
  onmessage?: () => void
  close() {}

  constructor() {
    FakeSocket.last = this
  }
}

function taskChanged() {
  act(() => FakeSocket.last.onmessage?.())
}

const TABLE: LibraryTable = {
  id: 1,
  name: 'orders',
  source: { kind: 'path', path: 's3://lake/orders' },
  report: {
    result: 'readable',
    format: 'delta',
    problems: [],
    format_version: 'reader 1, writer 2',
    features: [],
    last_writer: null,
    table_id: 'one',
    location: 's3://lake/orders',
    files: 7,
    bytes: 1000,
    rows: 10,
  },
  reported_at: '2026-12-30T12:00:00Z',
  check_error: null,
  recreated_at: null,
  created_at: '2026-12-30T12:00:00Z',
}

function task(changes: Partial<Task> = {}): Task {
  return {
    id: 1,
    task_type: 'inspect',
    table_id: 1,
    table_name: 'orders',
    arguments: {},
    status: 'running',
    progress_current: 3,
    progress_total: 8,
    progress_message: 'Listing files',
    result_summary: null,
    created_at: '2026-12-30T12:00:00Z',
    completed_at: null,
    ...changes,
  }
}

function snapshot(version: number, changes: Partial<Snapshot> = {}): Snapshot {
  return {
    snapshot_id: `${version}`,
    parent_id: null,
    committed_at: '2026-12-30T12:00:00Z',
    operation: 'WRITE',
    schema_id: 0,
    totals: 'known',
    data_files: 100 + version,
    delete_files: 0,
    bytes: 2_000_000,
    stored_rows: 5000,
    rows: 4900,
    deleted_rows: 100,
    in_table: true,
    is_current: false,
    ...changes,
  }
}

const COMPLETE: Inspection = {
  id: 1,
  task_id: 1,
  result: 'complete',
  missing: [],
  snapshot_id: '1',
  new_snapshots: 1,
  started_at: '2026-12-30T12:00:00Z',
  finished_at: '2026-12-30T12:00:02Z',
}

let current: LibraryTable
let tasks: Task[]
let inspections: Inspection[]
let snapshots: Snapshot[]
let started: string[]

const server = setupServer(
  http.get('/api/catalogs', () => HttpResponse.json([])),
  http.get('/api/tables/1', () => HttpResponse.json(current)),
  http.get('/api/tasks', ({ request }) => {
    const id = Number(new URL(request.url).searchParams.get('table_id'))
    return HttpResponse.json(tasks.filter((each) => each.table_id === id))
  }),
  http.get('/api/tables/1/inspections', () => HttpResponse.json(inspections)),
  http.get('/api/tables/1/snapshots', ({ request }) => {
    const query = new URL(request.url).searchParams
    const [limit, offset] = [Number(query.get('limit')), Number(query.get('offset'))]
    return HttpResponse.json({
      total: snapshots.length,
      unread: snapshots.filter((each) => each.totals === 'not_read').length,
      snapshots: snapshots.slice(offset, offset + limit),
    })
  }),
  http.post('/api/tables/1/inspections', () => {
    started.push('inspect')
    tasks = [task({ status: 'pending', progress_total: 0, progress_message: null })]
    return HttpResponse.json(tasks[0], { status: 202 })
  }),
  http.post('/api/tables/1/older-versions', () => {
    started.push('older')
    tasks = [task({ task_type: 'read_older_versions', progress_message: 'Reading versions' })]
    return HttpResponse.json(tasks[0], { status: 202 })
  }),
  http.post('/api/tasks/1/cancel', () => {
    tasks = [task({ status: 'cancelled' })]
    return HttpResponse.json(tasks[0])
  }),
)

beforeAll(() => server.listen())
beforeEach(() => {
  vi.stubGlobal('WebSocket', FakeSocket)
  current = TABLE
  tasks = []
  inspections = []
  snapshots = []
  started = []
})
afterEach(() => {
  vi.unstubAllGlobals()
  server.resetHandlers()
})
afterAll(() => server.close())

function show(section = '') {
  const router = createMemoryRouter([{ path: '/tables/:id/:section?', element: <TableDetail /> }], {
    initialEntries: [`/tables/1${section}`],
  })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

test('an inspection shows its progress, and its results when it ends', async () => {
  show('/history')
  expect(await screen.findByText('Not inspected yet')).toBeInTheDocument()
  expect(await screen.findByText(/^No versions yet/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Inspect' }))
  expect(await screen.findByText('Waiting for a worker')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Inspecting…' })).toBeDisabled()
  expect(screen.getByText('Looking for versions…')).toBeInTheDocument()
  expect(started).toEqual(['inspect'])

  tasks = [task()]
  taskChanged()
  expect(await screen.findByText('Listing files (3 of 8)')).toBeInTheDocument()
  expect(screen.getByRole('progressbar')).toHaveAttribute('value', '3')

  tasks = [task({ status: 'completed' })]
  inspections = [COMPLETE]
  snapshots = [snapshot(1, { is_current: true })]
  current = { ...TABLE, report: { ...TABLE.report, files: 9999 } }
  taskChanged()
  expect(await screen.findByText('Current')).toBeInTheDocument()
  expect(await screen.findByText(/^Last inspected/)).toBeInTheDocument()
  expect(screen.queryByRole('progressbar')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Inspect' })).toBeEnabled()
  fireEvent.click(screen.getByRole('link', { name: 'Overview' }))
  expect(await screen.findByText('9,999')).toBeInTheDocument()
})

test('a running inspection can be cancelled', async () => {
  tasks = [task()]
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
  expect(await screen.findByText(/was cancelled/)).toBeInTheDocument()
})

test('what went wrong is said once', async () => {
  tasks = [task({ status: 'failed', progress_message: 'Not reachable' })]
  current = { ...TABLE, check_error: 'Not reachable' }
  show()
  expect(await screen.findByText(/could not be opened: Not reachable/)).toBeInTheDocument()
  await screen.findByText('Not inspected yet')
  expect(screen.queryByText(/The last inspection failed/)).not.toBeInTheDocument()

  current = TABLE
  tasks = [task({ id: 2, status: 'failed', progress_message: 'The worker stopped' })]
  taskChanged()
  expect(
    await screen.findByText('The last inspection failed: The worker stopped.'),
  ).toBeInTheDocument()
})

test('an incomplete inspection names what is missing', async () => {
  tasks = [task({ status: 'completed' })]
  inspections = [{ ...COMPLETE, result: 'partial', missing: ['The list of files: No permission'] }]
  show()
  expect(await screen.findByText(/The list of files: No permission\.$/)).toBeInTheDocument()
})

test('the history says what is not known instead of showing a number', async () => {
  snapshots = [
    snapshot(5, { is_current: true }),
    snapshot(4, { rows: null, delete_files: 3, deleted_rows: 2 }),
    snapshot(3, {
      in_table: false,
      data_files: null,
      stored_rows: null,
      rows: null,
      deleted_rows: null,
      bytes: null,
    }),
    snapshot(2, { totals: 'not_read', operation: null }),
    snapshot(1, { totals: 'unavailable' }),
  ]
  show('/history')
  const history = within(await screen.findByRole('region', { name: 'History' }))
  const rows = (await history.findAllByRole('row')).slice(1).map((row) => row.textContent)
  expect(rows[0]).toMatch(/Current5DetailsFilesSampleCompareWRITE10504,900100 \(2%\) deleted2 MB$/)
  expect(rows[1]).toMatch(
    /4DetailsFilesSampleCompareWRITE10435,000before deletesAt most 2 \(less than 0.1%\) deleted2 MB$/,
  )
  expect(rows[2]).toMatch(/Gone from the table3DetailsFilesCompareWRITEUnknown0UnknownUnknown$/)
  expect(rows[3]).toMatch(/2DetailsFilesSampleCompareUnknownTotals not read yet$/)
  expect(rows[4]).toMatch(/1DetailsFilesSampleCompareWRITETotals no longer available$/)
})

test('a version opens to show what its writer recorded', async () => {
  snapshots = [snapshot(5, { is_current: true, parent_id: '4' }), snapshot(4)]
  const asked: string[] = []
  server.use(
    http.get('/api/tables/1/snapshots/:version', ({ params }) => {
      asked.push(`${params.version}`)
      return HttpResponse.json({
        snapshot: snapshots[0],
        written_by: 'Trino or Athena',
        recorded: {
          'added-records': '1200',
          'added-files-size': '3000000',
          executionTimeMs: '5086',
          'added-data-files': 'many',
          trino_query_id: '20270101_1',
        },
      })
    }),
  )
  show('/history')
  const button = await screen.findByRole('button', { name: 'Details of 5' })
  expect(asked).toEqual([])
  fireEvent.click(button)
  const facts = (await screen.findAllByRole('term')).map(
    (term) => `${term.textContent}: ${term.nextSibling?.textContent}`,
  )
  expect(facts).toEqual([
    'Written by: Trino or Athena',
    'Made from: 4',
    'Deleted rows that are still stored: 100 (2%)',
    'Rows added: 1,200',
    'Size added: 3 MB',
    'Time it took: 5.09 s',
    // Not a number, so it is shown as it is.
    'added-data-files: many',
    'trino_query_id: 20270101_1',
  ])
  expect(asked).toEqual(['5'])
  expect(button).toHaveAttribute('aria-expanded', 'true')
  fireEvent.click(button)
  expect(screen.queryByRole('term')).not.toBeInTheDocument()
})

test('details that can not be loaded say so', async () => {
  snapshots = [snapshot(5)]
  server.use(
    http.get('/api/tables/1/snapshots/5', () =>
      HttpResponse.json({ detail: 'No inspection has found this version' }, { status: 404 }),
    ),
  )
  show('/history')
  fireEvent.click(await screen.findByRole('button', { name: 'Details of 5' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('No inspection has found this version')
})

test('older versions are read on request, and long histories are loaded in parts', async () => {
  snapshots = Array.from({ length: 120 }, (_, index) =>
    snapshot(119 - index, { totals: index < 100 ? 'known' : 'not_read' }),
  )
  show('/history')
  expect(await screen.findByText('120 versions')).toBeInTheDocument()
  expect(screen.getAllByRole('row')).toHaveLength(51)
  fireEvent.click(screen.getByRole('button', { name: 'Show more (70 left)' }))
  await waitFor(() => expect(screen.getAllByRole('row')).toHaveLength(101))
  fireEvent.click(screen.getByRole('button', { name: 'Show more (20 left)' }))
  await waitFor(() => expect(screen.getAllByRole('row')).toHaveLength(121))
  expect(screen.queryByRole('button', { name: /Show more/ })).not.toBeInTheDocument()

  expect(screen.getByText('20 older versions have no totals yet.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Read the totals of these' }))
  expect(await screen.findByText('Reading versions (3 of 8)')).toBeInTheDocument()
  expect(started).toEqual(['older'])
  // Reading them is not an inspection.
  expect(screen.getByRole('button', { name: 'Inspect' })).toBeEnabled()

  snapshots = snapshots.map((each) => ({ ...each, totals: 'known' }))
  tasks = [task({ task_type: 'read_older_versions', status: 'completed' })]
  taskChanged()
  await waitFor(() => expect(screen.queryAllByText('Totals not read yet')).toEqual([]))
  expect(screen.queryByText(/have no totals yet/)).not.toBeInTheDocument()
})

test('the whole history is saved, not only what was loaded', async () => {
  snapshots = Array.from({ length: 620 }, (_, index) =>
    snapshot(620 - index, index ? {} : { is_current: true }),
  )
  server.use(
    http.get('/api/tables/1/details', () =>
      HttpResponse.json({
        refs: [
          { name: 'main', kind: 'branch', snapshot_id: '620' },
          { name: 'audit', kind: 'tag', snapshot_id: '620' },
        ],
      }),
    ),
  )
  show('/history')
  const saved = catchSaved()
  fireEvent.click(await screen.findByRole('button', { name: 'Save as CSV' }))
  await waitFor(() => expect(saved).toHaveLength(1))
  expect(saved[0].name).toBe('orders-history.csv')
  const lines = saved[0].text.split('\r\n')
  expect(lines).toHaveLength(622)
  expect(lines[1]).toMatch(
    /^orders,620,.*,yes,yes,"branch main; tag audit",known,720,0,4900,5000,100,/,
  )
  expect(lines[620]).toMatch(/^orders,1,/)
})
