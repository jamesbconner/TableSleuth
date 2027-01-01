import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { Dashboard as DashboardData, Limit, Task } from '@/api/types'
import Dashboard from '@/pages/Dashboard'
import Limits from '@/pages/Limits'

const updates = vi.hoisted(() => ({ changed: () => {} }))
vi.mock('@/api/taskUpdates', () => ({
  listenForTaskUpdates: (on: { onConnected: () => void; onTaskChanged: () => void }) => {
    updates.changed = on.onTaskChanged
    on.onConnected()
    return () => {}
  },
}))

const EMPTY: DashboardData = {
  tables: 0,
  bytes: 0,
  sizes_unknown: 0,
  by_table: [],
  levels: { low: 0, medium: 0, high: 0 },
  findings: [],
  changes: [],
  not_checked: [],
}

const TASK: Task = {
  id: 7,
  task_type: 'inspect',
  table_id: 1,
  table_name: 'sales.orders',
  arguments: {},
  status: 'running',
  progress_current: 1,
  progress_total: 4,
  progress_message: 'Reading files',
  result_summary: null,
  created_at: '2026-12-01T10:00:00Z',
  completed_at: null,
}

const LIMITS: Limit[] = [
  {
    name: 'small_file_bytes',
    rule: 'Many small files',
    label: 'A file is small below',
    unit: 'bytes',
    levels: [],
    values: [32_000_000],
    defaults: [32_000_000],
  },
  {
    name: 'deleted_part',
    rule: 'Deleted rows',
    label: 'Deleted part',
    unit: 'percent',
    levels: ['medium', 'high'],
    values: [0.07, 0.29],
    defaults: [0.1, 0.3],
  },
]

let dashboard: DashboardData
let tasks: Task[]
const server = setupServer(
  http.get('/api/dashboard', () => HttpResponse.json(dashboard)),
  http.get('/api/tasks', () => HttpResponse.json(tasks)),
  http.get('/api/limits', () => HttpResponse.json(LIMITS)),
)

beforeAll(() => server.listen())
beforeEach(() => {
  dashboard = EMPTY
  tasks = []
})
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function open(path: string) {
  const router = createMemoryRouter(
    [
      { path: '/', element: <Dashboard /> },
      { path: '/limits', element: <Limits /> },
    ],
    { initialEntries: [path] },
  )
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

test('an empty library asks for a table', async () => {
  open('/')
  expect(await screen.findByRole('link', { name: 'Add a table' })).toHaveAttribute(
    'href',
    '/tables/add',
  )
  expect(screen.queryByText('Open findings')).not.toBeInTheDocument()
})

test('shows findings, unchecked tables and changes, each with its table', async () => {
  const table = { table_id: 1, table_name: 'sales.orders' }
  const at = '2026-12-01T10:00:00Z'
  dashboard = {
    tables: 2,
    bytes: 15_900_000_000,
    sizes_unknown: 1,
    by_table: [{ table_id: 1, low: 60, medium: 0, high: 1 }],
    levels: { low: 60, medium: 0, high: 1 },
    findings: [
      {
        ...table,
        rule: 'small_files',
        level: 'high',
        title: 'Many small files',
        subject: '',
        first_seen_at: at,
      },
    ],
    changes: [
      { ...table, kind: 'resolved', at, title: 'Deleted rows', versions: null },
      { ...table, kind: 'new_versions', at, title: null, versions: 1 },
    ],
    not_checked: [{ table_id: 2, table_name: 'sales.returns', reason: 'Access denied' }],
  }
  open('/')
  const numbers = within(await screen.findByRole('list', { name: 'All tables' }))
  const links = numbers.getAllByRole('link')
  expect(links.map((link) => [link.textContent, link.getAttribute('href')])).toEqual([
    ['Tables2', '/tables'],
    [
      'Size of the current versions15.9 GBWithout 1 table of unknown size',
      '/tables?sort=bytes&descending=true',
    ],
    ['Open findings611 high, 60 low', '/tables?sort=findings&descending=true'],
    ['Tables not checked1', '#unchecked'],
  ])
  const findings = within(screen.getByRole('region', { name: 'Open findings' }))
  expect(findings.getByText('Showing the worst 1.')).toBeInTheDocument()
  expect(findings.getByText('Many small files')).toBeInTheDocument()
  expect(findings.getByRole('link', { name: 'sales.orders' })).toHaveAttribute(
    'href',
    '/tables/1/findings',
  )
  const unchecked = within(screen.getByRole('region', { name: 'Not checked' }))
  expect(unchecked.getByText('Access denied.')).toBeInTheDocument()
  expect(screen.getByText('Resolved: Deleted rows')).toBeInTheDocument()
  expect(screen.getByText('1 new version')).toBeInTheDocument()
})

test('a size that is not known is not shown as zero', async () => {
  dashboard = { ...EMPTY, tables: 2, sizes_unknown: 2 }
  open('/')
  const size = await screen.findByRole('link', { name: /^Size/ })
  expect(size).toHaveTextContent(/Unknown$/)
  // There is no list to go to.
  expect(screen.queryByRole('link', { name: /^Tables not checked/ })).not.toBeInTheDocument()
  expect(screen.getByText('Tables not checked')).toBeInTheDocument()
})

test('shows running tasks, and loads the findings again when one ends', async () => {
  dashboard = { ...EMPTY, tables: 1 }
  tasks = [TASK]
  open('/')
  expect(await screen.findByRole('region', { name: 'Running now' })).toBeInTheDocument()
  expect(await screen.findByText('None in the tables that were checked.')).toBeInTheDocument()

  dashboard = { ...dashboard, levels: { low: 0, medium: 3, high: 0 } }
  tasks = [{ ...TASK, status: 'completed' }]
  updates.changed()
  expect(await screen.findByText('3 medium')).toBeInTheDocument()
  expect(screen.queryByText('Running now')).not.toBeInTheDocument()
})

test('says so when the dashboard cannot be loaded', async () => {
  server.use(http.get('/api/dashboard', () => new HttpResponse(null, { status: 500 })))
  open('/')
  expect(await screen.findByRole('alert')).toHaveTextContent('could not be loaded')
})

test('limits are shown in units that people use, and saved in those of the API', async () => {
  let sent: unknown
  server.use(
    http.put('/api/limits', async ({ request }) => {
      sent = await request.json()
      return HttpResponse.json(LIMITS)
    }),
  )
  open('/limits')
  const size = await screen.findByRole('spinbutton', { name: 'A file is small below' })
  expect(size).toHaveValue(32)
  expect(screen.getByRole('spinbutton', { name: 'Medium' })).toHaveValue(7)
  expect(screen.getByRole('spinbutton', { name: 'High' })).toHaveValue(29)

  fireEvent.change(size, { target: { value: '16' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save the limits' }))
  expect(await screen.findByRole('status')).toHaveTextContent('Saved.')
  // Exactly 0.07 and 0.29, not 0.07000000000000001.
  expect(sent).toEqual({ limits: { small_file_bytes: [16_000_000], deleted_part: [0.07, 0.29] } })

  fireEvent.click(screen.getByRole('button', { name: 'Fill in the defaults' }))
  expect(size).toHaveValue(32)
  expect(screen.getByRole('spinbutton', { name: 'Medium' })).toHaveValue(10)
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
})

test('keeps what was typed when limits are refused', async () => {
  server.use(
    http.put('/api/limits', () =>
      HttpResponse.json({ detail: 'Deleted part: too low' }, { status: 422 }),
    ),
  )
  open('/limits')
  const medium = await screen.findByRole('spinbutton', { name: 'Medium' })
  fireEvent.change(medium, { target: { value: '50' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save the limits' }))
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('too low'))
  expect(medium).toHaveValue(50)
})
