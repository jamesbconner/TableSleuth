import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { ParquetColumn, ParquetFile, SkipCheck, Task } from '@/api/types'
import ParquetFiles from '@/pages/ParquetFiles'

const updates = vi.hoisted(() => ({ changed: () => {} }))
vi.mock('@/api/taskUpdates', () => ({
  listenForTaskUpdates: (on: { onConnected: () => void; onTaskChanged: () => void }) => {
    updates.changed = on.onTaskChanged
    on.onConnected()
    return () => {}
  },
}))

const PATH = '/tables/a.parquet'

function column(path: string, changes: Partial<ParquetColumn> = {}): ParquetColumn {
  return {
    path,
    type: 'INT64',
    physical_type: 'INT64',
    values: 1000,
    nulls: 0,
    smallest: '1',
    largest: '9',
    bytes: 100,
    unpacked_bytes: 100,
    compression: ['SNAPPY'],
    encodings: ['PLAIN'],
    page_index: 0,
    bloom_filter: 0,
    shapes: null,
    definition_level: 1,
    repetition_level: 0,
    places: null,
    ...changes,
  }
}

const GROUP = { rows: 250, bytes: 100, unpacked_bytes: 100, sorted_by: [] }
const CHECK: SkipCheck = {
  row_groups: 4,
  rows: 1000,
  by_limits: 1,
  with_bloom_filter: 3,
  by_bloom_filter: 2,
  with_page_index: 1,
  pages: 5,
  by_page_index: 4,
  rows_left: 50,
}

let file: ParquetFile
let tasks: Task[]
let check: SkipCheck
let sent: { search: string; body: unknown }[]

const server = setupServer(
  http.get('/api/parquet', () => HttpResponse.json(file)),
  http.get('/api/parquet/profiles', () => HttpResponse.json({ columns: [], profiles: [] })),
  http.get('/api/tasks', () => HttpResponse.json(tasks)),
  http.get('/api/parquet/checks/5', () => HttpResponse.json(check)),
  http.post('/api/parquet/checks', async ({ request }) => {
    sent.push({ search: new URL(request.url).search, body: await request.json() })
    tasks = [task()]
    return HttpResponse.json(tasks[0], { status: 202 })
  }),
)

function task(changes: Partial<Task> = {}): Task {
  return {
    id: 5,
    task_type: 'check_file',
    table_id: null,
    table_name: null,
    arguments: { path: PATH, column: 'id', value: '7' },
    status: 'running',
    progress_current: 0,
    progress_total: 0,
    progress_message: 'Reading indexes',
    result_summary: null,
    created_at: '2026-12-30T12:00:00Z',
    completed_at: null,
    ...changes,
  }
}

beforeAll(() => server.listen())
beforeEach(() => {
  file = {
    kind: 'file',
    path: PATH,
    bytes: 1000,
    rows: 1000,
    written_by: null,
    format_version: '2.6',
    footer_bytes: 100,
    names: ['id', 'list'],
    row_groups: [GROUP, GROUP, GROUP, GROUP],
    columns: [column('id'), column('list.element')],
    variants: [],
    parts: null,
  }
  tasks = []
  check = CHECK
  sent = []
})
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function open() {
  const router = createMemoryRouter([{ path: '/parquet', element: <ParquetFiles /> }], {
    initialEntries: [`/parquet?path=${encodeURIComponent(PATH)}`],
  })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

const section = () => within(screen.getByRole('region', { name: 'What can be skipped' }))

test('a value is checked, and each step is shown', async () => {
  open()
  fireEvent.change(await screen.findByLabelText('Value to look for'), { target: { value: '7' } })
  expect(section().queryByRole('option', { name: 'list' })).not.toBeInTheDocument()
  fireEvent.click(section().getByRole('button', { name: 'Check' }))
  expect(await screen.findByText(/Reading indexes/)).toBeInTheDocument()
  expect(sent).toEqual([
    { search: `?${new URLSearchParams({ path: PATH })}`, body: { column: 'id', value: '7' } },
  ])

  tasks = [task({ status: 'completed' })]
  updates.changed()
  expect(await screen.findByText('50 of 1,000 rows have to be read (5.0%)')).toBeInTheDocument()
  expect(screen.getByText('Rule out 1 of 4 row groups')).toBeInTheDocument()
  expect(screen.getByText('Rule out 2 of 3 row groups')).toBeInTheDocument()
  expect(screen.getByText('Rule out 4 of 5 pages')).toBeInTheDocument()
})

test('says when a file has no indexes, or nothing is left', async () => {
  tasks = [task({ status: 'completed' })]
  check = {
    ...CHECK,
    with_bloom_filter: 0,
    by_bloom_filter: 0,
    with_page_index: 0,
    pages: 0,
    by_page_index: 0,
    rows_left: 750,
  }
  open()
  expect(await screen.findAllByText('None in the 3 row groups left')).toHaveLength(2)
})

test('says when the value is not there', async () => {
  tasks = [task({ status: 'completed' })]
  check = { ...CHECK, by_limits: 4, with_bloom_filter: 0, by_bloom_filter: 0, rows_left: 0 }
  open()
  expect(await screen.findByText(/The value is not in this file/)).toBeInTheDocument()
  expect(screen.getAllByText('Nothing is left to check')).toHaveLength(2)
})

test('a failed check says why', async () => {
  tasks = [task({ status: 'failed', progress_message: 'The value is not one' })]
  open()
  expect(
    await screen.findByText('The file could not be checked: The value is not one.'),
  ).toBeInTheDocument()
})

test('columns show their indexes and the area of shapes', async () => {
  file.columns = [
    column('id', { page_index: 4, bloom_filter: 1 }),
    column('place', {
      type: 'Geometry (WGS 84)',
      smallest: null,
      largest: null,
      shapes: { kinds: ['point'], x: [-5, 10], y: [0, 2.5], z: null },
    }),
  ]
  open()
  expect(await screen.findByText('With page index, bloom filter in 1 of 4')).toBeInTheDocument()
  const place = within(screen.getByRole('row', { name: /place/ }))
  expect(place.getAllByText(/^x -5/)[0]).toHaveTextContent('x -5 to 10')
  expect(place.getAllByText('point')[0]).toBeInTheDocument()
  expect(place.queryByText(/^z/)).not.toBeInTheDocument()
})

test('variants show which fields have their own columns', async () => {
  file.variants = [
    {
      path: 'details',
      bytes: 1000,
      fields: [
        { name: 'city', type: 'String', bytes: 600, values: 10, other_values: 0 },
        { name: '', type: 'Int64', bytes: 200, values: 8, other_values: 2 },
        { name: 'visits', type: 'Int64', bytes: 50, values: 0, other_values: 10 },
      ],
    },
    { path: 'plain', bytes: 500, fields: [] },
  ]
  open()
  expect(await screen.findByText(/2 fields have their values/)).toHaveTextContent(
    '800 bytes of 1 KB',
  )
  expect(screen.getByText('the value itself')).toBeInTheDocument()
  expect(screen.getByText(/^2 of 10 values have another type/)).toBeInTheDocument()
  expect(screen.getByText(/^Its values have another type/)).toBeInTheDocument()
  expect(screen.getByText(/No field has its values/)).toHaveTextContent('all 500 bytes')
})
