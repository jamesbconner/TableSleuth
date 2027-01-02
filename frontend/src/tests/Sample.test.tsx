import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { LibraryTable, Sample, Snapshot, Task } from '@/api/types'
import ParquetFiles from '@/pages/ParquetFiles'
import TableDetail from '@/pages/TableDetail'

class FakeSocket {
  static open: FakeSocket[] = []
  onmessage?: () => void
  close() {}

  constructor() {
    FakeSocket.open.push(this)
  }
}

const TABLE = {
  id: 1,
  name: 'orders',
  source: { kind: 'path', path: 's3://lake/orders' },
  report: { result: 'readable', format: 'delta', problems: [], features: [], location: null },
  created_at: '2026-12-30T12:00:00Z',
} as unknown as LibraryTable

const FILE = {
  kind: 'file',
  path: 's3://lake/a b.parquet',
  bytes: 1200,
  rows: 30,
  written_by: null,
  format_version: '2.6',
  footer_bytes: 200,
  names: ['id'],
  variants: [],
  row_groups: [],
  columns: [],
}

function column(name: string, type = 'VARCHAR', canShow = true): Sample['columns'][number] {
  return { name, type, can_show: canShow }
}

function task(changes: Partial<Task>): Task {
  return {
    id: 5,
    task_type: 'sample',
    table_id: 1,
    table_name: 'orders',
    arguments: { snapshot_id: '7' },
    status: 'running',
    progress_current: 0,
    progress_total: 0,
    progress_message: 'Reading rows',
    result_summary: null,
    created_at: '2026-12-30T12:00:00Z',
    completed_at: null,
    ...changes,
  }
}

function version(id: string, changes: Partial<Snapshot> = {}) {
  const snapshot = { snapshot_id: id, committed_at: '2026-12-30T12:00:00Z', in_table: true }
  return { ...snapshot, is_current: false, ...changes } as Snapshot
}

let inTable: boolean
let versions: Snapshot[]
let tasks: Task[]
let sample: Sample | null
let asked: string[]
let bodies: unknown[]
let names: string[]

async function start({ request }: { request: Request }) {
  bodies.push(await request.json())
  asked.push(new URL(request.url).pathname + new URL(request.url).search)
  const file = request.url.includes('/parquet/')
  tasks = [
    file
      ? task({
          task_type: 'sample_file',
          table_id: null,
          arguments: { path: FILE.path, catalog: 'glue' },
        })
      : task({}),
  ]
  return HttpResponse.json(tasks[0], { status: 202 })
}

const server = setupServer(
  http.get('/api/tables/1', () => HttpResponse.json(TABLE)),
  http.get('/api/parquet/profiles', () => HttpResponse.json({ columns: [], profiles: [] })),
  http.get('/api/tasks', () => HttpResponse.json(tasks)),
  http.get('/api/tables/1/inspections', () => HttpResponse.json([])),
  http.get('/api/tables/1/snapshots', () =>
    HttpResponse.json({ total: versions.length, unread: 0, snapshots: versions }),
  ),
  http.get('/api/tables/1/snapshots/:version/files', ({ params }) =>
    HttpResponse.json({
      snapshot: {
        snapshot_id: params.version === 'current' ? '7' : params.version,
        committed_at: '2026-12-30T12:00:00Z',
        in_table: inTable,
        is_current: inTable,
      },
    }),
  ),
  http.get('/api/tables/1/snapshots/:version/schema', () =>
    HttpResponse.json({
      snapshot: version('7'),
      columns: names.map((path) => ({ path, nested: path === 'address.city' })),
    }),
  ),
  http.get('/api/parquet', () => HttpResponse.json(FILE)),
  http.post('/api/tables/1/snapshots/:version/sample', start),
  http.post('/api/parquet/sample', start),
  http.get('/api/samples/5', () =>
    sample
      ? HttpResponse.json(sample)
      : HttpResponse.json({ detail: 'These rows are no longer kept' }, { status: 404 }),
  ),
)

beforeAll(() => server.listen())
beforeEach(() => {
  vi.stubGlobal('WebSocket', FakeSocket)
  FakeSocket.open = []
  inTable = true
  versions = [version('7', { is_current: true }), version('6'), version('5', { in_table: false })]
  tasks = []
  asked = []
  bodies = []
  names = []
  sample = {
    columns: [column('id', 'BIGINT'), column('name'), column('place', 'GEOMETRY', false)],
    more_columns: 0,
    rows: [
      ['1152921504606846976', '', null],
      [null, 'Ann', null],
    ],
    read_at: '2026-12-30T12:00:00Z',
  }
})
afterEach(() => {
  server.resetHandlers()
  vi.unstubAllGlobals()
})
afterAll(() => server.close())

function show(address: string) {
  const router = createMemoryRouter(
    [
      { path: '/tables/:id/:section?', element: <TableDetail /> },
      { path: '/parquet', element: <ParquetFiles /> },
    ],
    { initialEntries: [address] },
  )
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queries}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

/** The worker is done, and says so. */
function finish(changes: Partial<Task> = { status: 'completed' }) {
  tasks = [{ ...tasks[0], ...changes }]
  act(() => FakeSocket.open.forEach((socket) => socket.onmessage?.()))
}

test('rows are read only when asked for, and then shown', async () => {
  show('/tables/1/sample')
  const button = await screen.findByRole('button', { name: 'Read rows' })
  expect(asked).toEqual([])
  fireEvent.click(button)

  expect(await screen.findByText('Reading rows')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument()
  finish()

  const rows = within(await screen.findByRole('region', { name: 'Sample rows' })).getAllByRole(
    'row',
  )
  const cells = rows.slice(1).map((row) =>
    within(row)
      .getAllByRole('cell')
      .map((cell) => cell.textContent),
  )
  expect(cells).toEqual([
    ['1152921504606846976', 'empty text', 'not shown'],
    ['null', 'Ann', 'not shown'],
  ])
  expect(screen.getByText('2 rows. 3 columns.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Read again' })).toBeInTheDocument()
})

test('how many rows and which columns can be chosen', async () => {
  names = ['id', 'address', 'address.city', 'note']
  show('/tables/1/sample')
  fireEvent.click(await screen.findByRole('button', { name: 'All columns' }))
  const boxes = screen.getAllByRole('checkbox')
  // Fields inside others can't be read alone.
  expect(boxes).toHaveLength(3)
  fireEvent.click(screen.getByRole('button', { name: 'None' }))
  expect(screen.getByRole('button', { name: 'Read rows' })).toBeDisabled()
  fireEvent.click(screen.getByRole('checkbox', { name: 'note' }))
  fireEvent.click(screen.getByRole('checkbox', { name: 'id' }))
  expect(screen.getByRole('button', { name: '2 of 3 columns' })).toBeVisible()
  fireEvent.change(screen.getByRole('combobox', { name: 'Rows' }), { target: { value: '1000' } })
  fireEvent.click(screen.getByRole('button', { name: 'Read rows' }))
  await waitFor(() => expect(bodies).toEqual([{ rows: 1000, columns: ['id', 'note'] }]))
  expect(await screen.findByText('Reading rows')).toBeInTheDocument()
  finish()
  // The choices stay, for reading again.
  expect(await screen.findByRole('button', { name: '2 of 3 columns' })).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: '2 of 3 columns' }))
  fireEvent.click(screen.getByRole('checkbox', { name: 'address' }))
  expect(screen.getByRole('button', { name: 'All columns' })).toBeVisible()
})

test('a column is found among many', async () => {
  names = Array.from({ length: 300 }, (_, index) => `c${index}`)
  show('/tables/1/sample')
  fireEvent.click(await screen.findByRole('button', { name: 'All columns' }))
  expect(screen.getAllByRole('checkbox')).toHaveLength(200)
  expect(screen.getByText(/The first 200 of 300/)).toBeVisible()
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'C299' } })
  expect(screen.getAllByRole('checkbox')).toHaveLength(1)
})

test('another version can be chosen, and its rows are read', async () => {
  show('/tables/1/sample')
  const chooser = await screen.findByRole('combobox', { name: 'Version' })
  expect(chooser).toHaveValue('7')
  const options = within(chooser).getAllByRole('option')
  expect(options.map((each) => each.textContent?.split(' · ').slice(1).join())).toEqual([
    '7,Current',
    '6',
    '5,Gone',
  ])
  // Its rows can't be read any more.
  expect(options[2]).toBeDisabled()

  chooser.focus()
  fireEvent.change(chooser, { target: { value: '6' } })
  expect(await screen.findByRole('region', { name: 'Sample of version 6' })).toBeInTheDocument()
  // The same one, so that the keyboard can go on.
  expect(chooser).toHaveFocus()
  expect(chooser).toHaveValue('6')
  fireEvent.click(await screen.findByRole('button', { name: 'Read rows' }))
  await waitFor(() => expect(asked).toEqual(['/api/tables/1/snapshots/6/sample']))
})

test('a version that is not in the list stays chosen', async () => {
  show('/tables/1/sample?version=2')
  const chooser = await screen.findByRole('combobox', { name: 'Version' })
  expect(chooser).toHaveValue('2')
  expect(screen.queryByRole('link', { name: 'Older ones' })).not.toBeInTheDocument()
})

test('very old versions are found in the history', async () => {
  server.use(
    http.get('/api/tables/1/snapshots', () =>
      HttpResponse.json({ total: 501, unread: 0, snapshots: versions }),
    ),
  )
  show('/tables/1/sample')
  expect(await screen.findByRole('link', { name: 'Older ones' })).toHaveAttribute(
    'href',
    '/tables/1/history',
  )
})

test('of very many columns some are shown, and any can be found', async () => {
  tasks = [task({ status: 'completed' })]
  const names = Array.from({ length: 60 }, (_, index) => `c${index}`)
  sample = {
    ...sample!,
    columns: names.map((name) => column(name)),
    more_columns: 5,
    rows: [names.map((name) => `value of ${name}`)],
  }
  show('/tables/1/sample')
  expect(
    await screen.findByText(/The first 50 of 65 columns.*Only the first 60 were read/),
  ).toBeInTheDocument()
  expect(screen.queryByText('value of c55')).not.toBeInTheDocument()

  fireEvent.change(screen.getByLabelText('Filter columns'), { target: { value: 'C55' } })
  expect(screen.getByText('value of c55')).toBeInTheDocument()
  expect(screen.queryByText('value of c5')).not.toBeInTheDocument()
  expect(screen.getByText(/1 of 65 columns match/)).toBeInTheDocument()
})

test('rows that are gone can be read again', async () => {
  tasks = [task({ status: 'completed' })]
  sample = null
  show('/tables/1/sample')
  expect(await screen.findByText('These rows are no longer kept.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Read rows' })).toBeEnabled()
})

test('says why rows could not be read', async () => {
  tasks = [task({ status: 'failed', progress_message: 'Stopped after 120 seconds' })]
  show('/tables/1/sample')
  expect(
    await screen.findByText('The rows could not be read: Stopped after 120 seconds.'),
  ).toBeInTheDocument()
})

test('a version that is gone has no rows to read', async () => {
  inTable = false
  show('/tables/1/sample?version=7')
  expect(await screen.findByText(/no longer has this version/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Read rows' })).not.toBeInTheDocument()
})

test('a Parquet file is read with the settings of its catalog', async () => {
  show('/parquet?path=s3%3A%2F%2Flake%2Fa+b.parquet&catalog=glue')
  fireEvent.click(await screen.findByRole('button', { name: 'Read rows' }))
  expect(await screen.findByText('Reading rows')).toBeInTheDocument()
  expect(bodies).toEqual([{ rows: 100, columns: null }])
  expect(asked).toEqual(['/api/parquet/sample?path=s3%3A%2F%2Flake%2Fa+b.parquet&catalog=glue'])

  finish()
  expect(await screen.findByText('Ann')).toBeInTheDocument()
  expect(screen.getByText(/first rows as they are stored/)).toBeInTheDocument()
})

test('rows of the same file with other settings are not shown', async () => {
  tasks = [task({ task_type: 'sample_file', status: 'completed', arguments: { path: FILE.path } })]
  show('/parquet?path=s3%3A%2F%2Flake%2Fa+b.parquet')
  expect(await screen.findByRole('button', { name: 'Read rows' })).toBeInTheDocument()
  expect(screen.queryByText('Ann')).not.toBeInTheDocument()
})
