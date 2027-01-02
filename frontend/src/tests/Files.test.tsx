import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { FilesOfSnapshot, LibraryTable, SnapshotFile, Task } from '@/api/types'
import TableDetail from '@/pages/TableDetail'
import { catchSaved } from './savedFiles'

class FakeSocket {
  static last: FakeSocket
  onmessage?: () => void
  close() {}

  constructor() {
    FakeSocket.last = this
  }
}

const TABLE = {
  id: 1,
  name: 'orders',
  source: { kind: 'path', path: 's3://lake/orders' },
  report: {
    result: 'readable',
    format: 'iceberg',
    problems: [],
    features: [],
    location: 's3://lake/orders',
  },
  reported_at: '2026-12-30T12:00:00Z',
  check_error: null,
  recreated_at: null,
  created_at: '2026-12-30T12:00:00Z',
} as unknown as LibraryTable

function file(name: string, changes: Partial<SnapshotFile> = {}): SnapshotFile {
  return {
    content: 'data',
    path: `s3://lake/orders/data/${name}`,
    address: `s3://lake/orders/data/${name}`,
    applies_to: null,
    format: 'PARQUET',
    partition: [['day', '1']],
    partition_label: 'day=1',
    rows: 10,
    bytes: 5_000_000,
    ...changes,
  }
}

const SIZES = [
  { min_bytes: 0, max_bytes: 1_000_000, files: 1, bytes: 40 },
  { min_bytes: 1_000_000, max_bytes: 32_000_000, files: 119, bytes: 600_000_000 },
  { min_bytes: 32_000_000, max_bytes: null, files: 0, bytes: 0 },
]

let found: FilesOfSnapshot
let tasks: Task[]
let asked: string[]

const server = setupServer(
  http.get('/api/tables/1', () => HttpResponse.json(TABLE)),
  http.get('/api/tasks', () => HttpResponse.json(tasks)),
  http.get('/api/tables/1/inspections', () => HttpResponse.json([])),
  http.get('/api/tables/1/snapshots/:version/files', ({ request, params }) => {
    asked.push(`${String(params.version)}${new URL(request.url).search}`)
    return HttpResponse.json(found)
  }),
  http.post('/api/tables/1/snapshots/77/files', () => {
    tasks = [
      {
        id: 5,
        task_type: 'list_files',
        table_id: 1,
        table_name: 'orders',
        arguments: { snapshot_id: '77' },
        status: 'running',
        progress_current: 1,
        progress_total: 4,
        progress_message: 'Listing files',
        result_summary: null,
        created_at: '2026-12-30T12:00:00Z',
        completed_at: null,
      },
    ]
    return HttpResponse.json(tasks[0], { status: 202 })
  }),
)

beforeAll(() => server.listen())
beforeEach(() => {
  vi.stubGlobal('WebSocket', FakeSocket)
  tasks = []
  asked = []
  found = {
    snapshot: {
      snapshot_id: '77',
      parent_id: null,
      committed_at: '2026-12-30T12:00:00Z',
      operation: 'append',
      schema_id: 0,
      totals: 'known',
      data_files: 2,
      delete_files: 1,
      bytes: 1,
      stored_rows: 1,
      deleted_rows: 0,
      rows: 1,
      in_table: true,
      is_current: true,
    },
    stored: true,
    contents: { data: 119, 'deletion vector': 1 },
    sizes: SIZES,
    total: 120,
    bytes: 2_000_000_000,
    files: [
      file('a.parquet'),
      file('v.puffin', {
        content: 'deletion vector',
        format: 'PUFFIN',
        applies_to: 's3://lake/orders/data/a.parquet',
      }),
      file('x', { content: 'deletion vector', path: null, format: null }),
    ],
  }
})
afterEach(() => {
  vi.unstubAllGlobals()
  server.resetHandlers()
})
afterAll(() => server.close())

function show(query = '') {
  const router = createMemoryRouter([{ path: '/tables/:id/:section?', element: <TableDetail /> }], {
    initialEntries: [`/tables/1/files${query}`],
  })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

test('files show their place in the table, and what a deletion vector is for', async () => {
  show()
  const rows = (await screen.findAllByRole('row')).slice(1).map((row) => row.textContent)
  expect(rows).toEqual([
    'data/a.parquetday=1105 MB',
    'data/v.puffindeletion vectorfor data/a.parquetday=1105 MB',
    'In the table’s logdeletion vectorday=1105 MB',
  ])
  expect(screen.getByRole('status')).toHaveTextContent('119 data files, 1 deletion vector, 2 GB')
  expect(asked).toEqual(['current?limit=50&offset=0'])
})

test('filters and sorting go in the address and to the server', async () => {
  const router = show('?version=77&page=2')
  fireEvent.change(await screen.findByRole('combobox', { name: 'Size' }), {
    target: { value: '4' },
  })
  fireEvent.change(screen.getByRole('combobox', { name: 'Kind' }), { target: { value: 'data' } })
  fireEvent.click(screen.getByRole('button', { name: 'Size' }))
  fireEvent.click(screen.getAllByRole('button', { name: 'day=1' })[0])
  const wanted = 'min_bytes=128000000&content=data&sort=bytes&descending=true&partition=day%3D1'
  expect(router.state.location.search).toBe(`?version=77&${wanted}`)
  await waitFor(() => expect(asked).toContain(`77?${wanted}&limit=50&offset=0`))
  expect(screen.getByRole('columnheader', { name: 'Size' })).toHaveAttribute(
    'aria-sort',
    'descending',
  )
  expect(screen.getByRole('status')).toHaveTextContent('120 of 120 match, 2 GB')

  fireEvent.click(screen.getByRole('button', { name: /Remove this filter/ }))
  expect(router.state.location.search).not.toContain('partition')
})

test('typing waits for a pause before it asks the server', async () => {
  show()
  const box = await screen.findByRole('searchbox', { name: 'Filter files' })
  for (const value of ['a', 'ab', 'abc']) fireEvent.change(box, { target: { value } })
  await waitFor(() => expect(asked[asked.length - 1]).toContain('search=abc'))
  // A late request of the test before can still arrive, for another version.
  expect(asked.filter((each) => each.startsWith('current'))).toHaveLength(2)
})

test('pages are links', async () => {
  const router = show('?page=2')
  const pages = within(await screen.findByRole('navigation', { name: 'Pages' }))
  expect(pages.getByText('Page 2 of 3')).toBeInTheDocument()
  expect(asked).toEqual(['current?limit=50&offset=50'])
  fireEvent.click(pages.getByRole('link', { name: 'Next' }))
  expect(router.state.location.search).toBe('?page=3')
  await waitFor(() => expect(pages.queryByRole('link', { name: 'Next' })).not.toBeInTheDocument())
})

test('a click on a size lists only those files, and another one all again', async () => {
  show()
  const sizes = within(await screen.findByRole('group', { name: 'Files by size' }))
  expect(sizes.getAllByRole('button').map((each) => each.getAttribute('aria-label'))).toEqual([
    'Under 1 MB: 1 file, 40 bytes',
    '1 MB to 32 MB: 119 files, 600 MB',
    '32 MB or more: 0 files, 0 bytes',
  ])
  expect(sizes.getByRole('button', { name: /^32 MB/ })).toBeDisabled()
  const middle = () => sizes.getByRole('button', { name: /^1 MB to/ })
  fireEvent.click(middle())
  await waitFor(() =>
    expect(asked[asked.length - 1]).toContain('min_bytes=1000000&max_bytes=32000000'),
  )
  expect(middle()).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByRole('combobox', { name: 'Size' })).toHaveDisplayValue('1 MB to 32 MB')
  fireEvent.click(middle())
  await waitFor(() => expect(middle()).toHaveAttribute('aria-pressed', 'false'))
  expect(screen.getByRole('combobox', { name: 'Size' })).toHaveDisplayValue('Any size')
})

test('a list that is not stored is read on request', async () => {
  const files = found
  found = { ...files, stored: false, contents: {}, total: 0, bytes: 0, files: [] }
  show('?version=77')
  fireEvent.click(await screen.findByRole('button', { name: 'List the files' }))
  expect(await screen.findByText('Listing files (1 of 4)')).toBeInTheDocument()

  found = files
  tasks = [{ ...tasks[0], status: 'completed' }]
  act(() => FakeSocket.last.onmessage?.())
  expect(await screen.findByText('data/a.parquet')).toBeInTheDocument()
})

test('a version that is gone cannot be listed any more', async () => {
  const snapshot = { ...found.snapshot, in_table: false, is_current: false }
  found = { snapshot, stored: false, contents: {}, sizes: [], total: 0, bytes: 0, files: [] }
  show('?version=77')
  expect(await screen.findByText(/were not listed while the table still had it/)).toBeVisible()
  expect(screen.getByText('Gone from the table')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'List the files' })).not.toBeInTheDocument()
})

test('a table without an inspected version says so', async () => {
  server.use(
    http.get('/api/tables/1/snapshots/:version/files', () =>
      HttpResponse.json({ detail: 'No inspection has found this version' }, { status: 404 }),
    ),
  )
  show()
  expect(await screen.findByText('No inspection has found this version.')).toBeInTheDocument()
})

test('a data file opens with the settings of its table', async () => {
  found.files[1].address = null
  show()
  const links = await screen.findAllByRole('link', { name: /^data\// })
  expect(links.map((link) => link.getAttribute('href'))).toEqual([
    '/parquet?path=s3%3A%2F%2Flake%2Forders%2Fdata%2Fa.parquet&table=1',
  ])
})

/** Gives the files in pages of two, whatever the page asks for, and can change the second page. */
function inPages(files: SnapshotFile[], second: Partial<FilesOfSnapshot> = {}) {
  server.use(
    http.get('/api/tables/1/snapshots/:version/files', ({ request, params }) => {
      const { search, searchParams } = new URL(request.url)
      asked.push(`${String(params.version)}${search}`)
      const offset = Number(searchParams.get('offset'))
      const page = { ...found, total: files.length, files: files.slice(offset, offset + 2) }
      return HttpResponse.json(offset ? { ...page, ...second } : page)
    }),
  )
}

test('every file that the filters let through is saved, not only this page', async () => {
  const names = ['a', 'b', 'c', 'd', 'e']
  inPages(names.map((name) => file(name, { partition_label: name === 'c' ? '' : 'day=1' })))
  show('?search=day&sort=bytes&page=2')
  const saved = catchSaved()
  fireEvent.click(await screen.findByRole('button', { name: 'Save as CSV' }))
  await waitFor(() => expect(saved).toHaveLength(1))
  expect(saved[0].name).toBe('orders-files-77.csv')
  const lines = saved[0].text.split('\r\n')
  expect(lines).toHaveLength(7)
  expect(lines[3]).toBe('data file,s3://lake/orders/data/c,,,PARQUET,10,5000000')
  // By its id, so that all pages are of the same version.
  expect(asked.slice(1)).toEqual(
    [0, 2, 4].map((offset) => `77?search=day&sort=bytes&limit=10000&offset=${offset}`),
  )
})

test.each([
  ['The list changed while it was read', { total: 4 }],
  ['The list changed while it was read', { files: [] }],
  ['This list is no longer kept', { stored: false, total: 0, files: [] }],
])('a part of the files is never saved: %s', async (reason, second) => {
  inPages(
    ['a', 'b', 'c'].map((name) => file(name)),
    second,
  )
  show()
  const saved = catchSaved()
  fireEvent.click(await screen.findByRole('button', { name: 'Save as CSV' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(reason)
  expect(saved).toEqual([])
  expect(screen.getByRole('button', { name: 'Save as CSV' })).toBeEnabled()
})
