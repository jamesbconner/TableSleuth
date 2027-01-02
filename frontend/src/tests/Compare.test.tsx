import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { ChangedFile, LibraryTable, Snapshot, TableComparison, Task } from '@/api/types'
import TableDetail from '@/pages/TableDetail'

class FakeSocket {
  close() {}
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

function snapshot(id: string, changes: Partial<Snapshot> = {}): Snapshot {
  return {
    snapshot_id: id,
    parent_id: null,
    committed_at: '2026-12-30T12:00:00Z',
    operation: 'append',
    schema_id: 0,
    totals: 'known',
    data_files: 5,
    delete_files: 0,
    bytes: 3_000_000,
    stored_rows: 1000,
    rows: 1000,
    deleted_rows: 0,
    in_table: true,
    is_current: false,
    ...changes,
  }
}

function file(change: ChangedFile['change'], path: string | null, more = {}): ChangedFile {
  return {
    change,
    content: 'data',
    path: path && `s3://lake/orders/${path}`,
    address: null,
    applies_to: null,
    format: 'PARQUET',
    partition: [],
    partition_label: '',
    rows: 100,
    bytes: 5_000_000,
    deleted_before: null,
    deleted_after: null,
    ...more,
  }
}

function task(status: Task['status'], version: string): Task {
  return {
    id: 5,
    task_type: 'list_files',
    table_id: 1,
    table_name: 'orders',
    arguments: { snapshot_id: version },
    status,
    progress_current: 1,
    progress_total: 4,
    progress_message: 'No permission',
    result_summary: null,
    created_at: '2026-12-30T12:00:00Z',
    completed_at: null,
  }
}

let found: TableComparison
let tasks: Task[]
let asked: string[]

const server = setupServer(
  http.get('/api/tables/1', () => HttpResponse.json(TABLE)),
  http.get('/api/tasks', () => HttpResponse.json(tasks)),
  http.get('/api/tables/1/inspections', () => HttpResponse.json([])),
  http.get('/api/tables/1/details', () => HttpResponse.json(null)),
  http.get('/api/tables/1/snapshots', () =>
    HttpResponse.json({
      total: 3,
      unread: 0,
      snapshots: [
        snapshot('9', { parent_id: '8' }),
        snapshot('8', { parent_id: '7' }),
        snapshot('7'),
      ],
    }),
  ),
  http.get('/api/tables/1/comparison', ({ request }) => {
    asked.push(new URL(request.url).search)
    return HttpResponse.json(found)
  }),
  http.post('/api/tables/1/comparison', ({ request }) => {
    asked.push(`POST ${new URL(request.url).search}`)
    tasks = [task('running', '7')]
    return HttpResponse.json(tasks, { status: 202 })
  }),
)

beforeAll(() => server.listen())
beforeEach(() => {
  vi.stubGlobal('WebSocket', FakeSocket)
  tasks = []
  asked = []
  found = {
    before: snapshot('7'),
    after: snapshot('9', {
      data_files: 7,
      delete_files: 1,
      bytes: 2_000_000,
      rows: null,
      deleted_rows: 30,
    }),
    not_listed: [],
    rows_to_read: { files: 3, bytes: 9000, every_file: false, times: 3, columns: ['id'] },
    schema_changes: [{ kind: 'added', column: 'note', before: null, after: 'string' }],
    files: {
      groups: [
        { change: 'added', content: 'data', files: 80, rows: 300, bytes: 4000 },
        { change: 'added', content: 'deletion vector', files: 1, rows: 7, bytes: 40 },
        { change: 'deletes changed', content: 'data', files: 1, rows: 100, bytes: 5_000_000 },
      ],
      unchanged: 4,
      total: 82,
      files: [
        file('added', 'data/a.parquet'),
        file('added', null, {
          content: 'deletion vector',
          applies_to: 's3://lake/orders/data/a.parquet',
        }),
        file('deletes changed', 'data/b.parquet', { deleted_before: 3, deleted_after: 10 }),
      ],
    },
  }
})
afterEach(() => {
  vi.unstubAllGlobals()
  server.resetHandlers()
})
afterAll(() => server.close())

function show(address = 'compare?before=7&after=9') {
  const router = createMemoryRouter([{ path: '/tables/:id/:section?', element: <TableDetail /> }], {
    initialEntries: [`/tables/1/${address}`],
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

const texts = (table: HTMLElement) =>
  within(table)
    .getAllByRole('row')
    .slice(1)
    .map((row) => row.textContent)

test('totals, schema and files say what is different, and what is not known', async () => {
  show()
  const [totals, files] = await screen.findAllByRole('table')
  expect(texts(totals)).toEqual([
    'Data files57+2',
    'Deletes01+1',
    'Rows in the files1,0001,000Same',
    'Rows after deletes1,000UnknownUnknown',
    'Size3 MB2 MB−1 MB',
    'Deleted rowsNoneAt most 30 (3%)Unknown',
  ])
  expect(screen.getByRole('region', { name: 'Schema' })).toHaveTextContent('note added as string')
  expect(texts(files)).toEqual([
    'Addeddata/a.parquet1005 MB',
    'Addeddeletion vectorIn the table’s logfor data/a.parquet1005 MB',
    'Deletes changeddata/b.parquet1003 → 10 deleted5 MB',
  ])
  expect(screen.getByRole('status')).toHaveTextContent('4 others are the same in both.')
})

test('one kind of change can be chosen, and is in the address', async () => {
  const router = show()
  fireEvent.click(await screen.findByRole('button', { name: 'Next' }))
  expect(router.state.location.search).toBe('?before=7&after=9&page=2')
  const added = screen.getByRole('button', { name: /^Added/ })
  expect(added).toHaveTextContent('80 data files300 rows, 4 KB1 deletion vector7 deletes, 40 bytes')
  fireEvent.click(added)
  expect(router.state.location.search).toBe('?before=7&after=9&change=added')
  await waitFor(() => expect(asked).toContain('?before=7&after=9&change=added&limit=50&offset=0'))
  expect(added).toHaveAttribute('aria-pressed', 'true')
  fireEvent.click(added)
  expect(router.state.location.search).toBe('?before=7&after=9')
  expect(screen.queryByRole('button', { name: /^Removed/ })).toBeNull()
})

test('missing lists are read on request, with their progress', async () => {
  found = { ...found, files: null, not_listed: ['7'] }
  show()
  expect(await screen.findByText(/those of one version have to be listed/)).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Compare the files' }))
  expect(
    await screen.findByRole('progressbar', { name: 'Progress of the file list' }),
  ).toBeVisible()
  expect(asked).toContain('POST ?before=7&after=9')
  expect(screen.getAllByRole('table')).toHaveLength(1)
})

test('a list that could not be read says why, and can be tried again', async () => {
  found = { ...found, files: null, not_listed: ['7', '9'] }
  tasks = [task('failed', '7')]
  show()
  expect(await screen.findByText(/could not be listed: No permission/)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Compare the files' })).toBeEnabled()
})

test('files of a version that is gone can not be compared', async () => {
  found = {
    ...found,
    files: null,
    not_listed: ['7'],
    before: snapshot('7', { in_table: false }),
    schema_changes: null,
  }
  show()
  expect(await screen.findByText(/The files can’t be compared/)).toBeVisible()
  expect(screen.getByText(/schema of one of these versions isn’t known/)).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Compare the files' })).toBeNull()
})

test('equal versions', async () => {
  found = {
    ...found,
    schema_changes: [],
    files: { groups: [], unchanged: 9, total: 0, files: [] },
  }
  show()
  expect(await screen.findByText('Both versions have the same files.')).toBeVisible()
  expect(screen.getByText('Both have the same schema.')).toBeVisible()
})

test('an address without two versions leads to the history', async () => {
  show('compare?before=7')
  const link = await screen.findByRole('link', { name: 'Choose two in the history' })
  expect(link).toHaveAttribute('href', '/tables/1/history')
  expect(asked).toEqual([])
})

test('an unknown version says so', async () => {
  server.use(
    http.get('/api/tables/1/comparison', () =>
      HttpResponse.json({ detail: 'No inspection has found this version' }, { status: 404 }),
    ),
  )
  show()
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'These can’t be compared: No inspection has found this version. Choose two in the history.',
  )
})

test('two versions are chosen in the history, in any order', async () => {
  show('history')
  const box = (version: string) => screen.findByRole('checkbox', { name: `Compare ${version}` })
  fireEvent.click(await box('7'))
  expect(screen.getByRole('status')).toHaveTextContent('Choose another snapshot to compare with.')
  fireEvent.click(await box('9'))
  expect(screen.getByRole('link', { name: 'Compare the two chosen snapshots' })).toHaveAttribute(
    'href',
    '/tables/1/compare?before=7&after=9',
  )
  expect(await box('8')).toBeDisabled()
  fireEvent.click(await box('9'))
  expect(await box('8')).toBeEnabled()
  expect(screen.getByRole('link', { name: 'Changes in 9' })).toHaveAttribute(
    'href',
    '/tables/1/compare?before=8&after=9',
  )
  expect(screen.queryByRole('link', { name: 'Changes in 7' })).toBeNull()
})
