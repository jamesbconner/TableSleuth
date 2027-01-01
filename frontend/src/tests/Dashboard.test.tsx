import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { Dashboard as DashboardData, Limit, RecentChanges, Task } from '@/api/types'
import Dashboard from '@/pages/Dashboard'
import Findings from '@/pages/Findings'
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
  recent: { found: 0, resolved: 0, new_versions: 0 },
  by_table: [],
  levels: { low: 0, medium: 0, high: 0 },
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
let changes: RecentChanges
let asked: string[]
const server = setupServer(
  http.get('/api/dashboard', () => HttpResponse.json(dashboard)),
  http.get('/api/changes', ({ request }) => {
    asked.push(new URL(request.url).search)
    return HttpResponse.json(changes)
  }),
  http.get('/api/tasks', () => HttpResponse.json(tasks)),
  http.get('/api/aws', () => HttpResponse.json({ state: 'ok', error: null })),
  http.get('/api/local-folders', () => HttpResponse.json({ state: 'not_set_up', error: null })),
  http.get('/api/catalogs', () => HttpResponse.json([])),
  http.get('/api/limits', () => HttpResponse.json(LIMITS)),
)

beforeAll(() => server.listen())
beforeEach(() => {
  dashboard = EMPTY
  tasks = []
  changes = { total: 0, changes: [] }
  asked = []
  window.localStorage.clear()
})
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function open(path: string) {
  const router = createMemoryRouter(
    [
      { path: '/', element: <Dashboard /> },
      { path: '/findings', element: <Findings /> },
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
  return router
}

test('an empty library asks for a table', async () => {
  open('/')
  expect(await screen.findByRole('link', { name: 'Add a table' })).toHaveAttribute(
    'href',
    '/tables/add',
  )
  expect(screen.queryByText('Open findings')).not.toBeInTheDocument()
  // Before there are tables, this says whether there is a place to find them.
  const connections = within(screen.getByRole('region', { name: 'Connections' }))
  expect(await connections.findByText('Connected')).toBeInTheDocument()
})

test('shows unchecked tables and changes, each with its table', async () => {
  const table = { table_id: 1, table_name: 'sales.orders' }
  const at = '2026-12-01T10:00:00Z'
  changes = {
    total: 12,
    changes: [
      { ...table, kind: 'resolved', at, title: 'Deleted rows', versions: null },
      { ...table, kind: 'new_versions', at, title: null, versions: 1 },
    ],
  }
  dashboard = {
    tables: 2,
    recent: { found: 3, resolved: 1, new_versions: 9 },
    by_table: [{ ...table, low: 60, medium: 0, high: 1 }],
    levels: { low: 60, medium: 0, high: 1 },
    not_checked: [{ table_id: 2, table_name: 'sales.returns', reason: 'Access denied' }],
  }
  open('/')
  const numbers = within(await screen.findByRole('list', { name: 'All tables' }))
  const links = numbers.getAllByRole('link')
  expect(links.map((link) => [link.textContent, link.getAttribute('href')])).toEqual([
    ['Tables2', '/tables'],
    ['Open findings611 high, 60 low', '/findings'],
    [
      'Table changes in past 7 days133 new findings, 1 resolved finding, 9 inspections with new versions',
      '#changes',
    ],
    ['Tables not checked1', '#unchecked'],
  ])
  const list = within(await screen.findByRole('list', { name: 'Table changes in past 7 days' }))
  expect(list.getAllByRole('link', { name: 'sales.orders' })[0]).toHaveAttribute(
    'href',
    '/tables/1/findings',
  )
  // They have their own page.
  expect(screen.queryByRole('region', { name: 'Open findings' })).not.toBeInTheDocument()
  const unchecked = within(screen.getByRole('region', { name: 'Not checked' }))
  expect(unchecked.getByText('Access denied.')).toBeInTheDocument()
  expect(screen.getByText('Resolved: Deleted rows')).toBeInTheDocument()
  expect(screen.getByText('1 new version')).toBeInTheDocument()
  expect(screen.getByText('Showing the newest 2 of 12.')).toBeInTheDocument()
})

test('changes can be filtered by table, and their number is remembered', async () => {
  const change = { table_id: 1, table_name: 'orders', at: '2026-12-01T10:00:00Z', title: null }
  changes = { total: 30, changes: [{ ...change, kind: 'new_versions', versions: 2 }] }
  dashboard = { ...EMPTY, tables: 1, recent: { found: 0, resolved: 0, new_versions: 30 } }
  const router = open('/')
  expect(await screen.findByText('Showing the newest 1 of 30.')).toBeInTheDocument()
  expect(asked).toEqual(['?limit=10&search='])

  fireEvent.change(screen.getByRole('combobox', { name: 'Show' }), { target: { value: '50' } })
  await waitFor(() => expect(asked[1]).toBe('?limit=50&search='))

  changes = { total: 0, changes: [] }
  const filter = screen.getByRole('searchbox', { name: 'Filter changes by table' })
  fireEvent.change(filter, { target: { value: 'x y' } })
  expect(await screen.findByText('No table with this name has changes.')).toBeInTheDocument()
  // Not for every letter.
  expect(asked.slice(2)).toEqual(['?limit=50&search=x+y'])
  expect(router.state.location.search).toBe('?q=x+y')

  cleanup()
  open('/?q=ord')
  expect(await screen.findByRole('combobox', { name: 'Show' })).toHaveValue('50')
  expect(screen.getByRole('searchbox', { name: 'Filter changes by table' })).toHaveValue('ord')
  await waitFor(() => expect(asked[3]).toBe('?limit=50&search=ord'))
})

test('high, medium and low findings look different', async () => {
  dashboard = {
    ...EMPTY,
    tables: 1,
    levels: { low: 3, medium: 2, high: 1 },
    by_table: [{ table_id: 1, table_name: 'orders', low: 3, medium: 2, high: 1 }],
  }
  open('/findings')
  const looks = [
    (await screen.findByText('1 high')).className,
    screen.getByText('2 medium').className,
    screen.getByText('3 low').className,
  ]
  expect(new Set(looks).size).toBe(3)
})

test('a number without a list leads nowhere', async () => {
  dashboard = { ...EMPTY, tables: 2 }
  open('/')
  const numbers = within(await screen.findByRole('list', { name: 'All tables' }))
  expect(numbers.getByText('Table changes in past 7 days')).toBeInTheDocument()
  expect(numbers.getAllByRole('link').map((link) => link.textContent)).toEqual([
    'Tables2',
    'Open findings0',
  ])
})

test('the findings of all tables are shown by table, and loaded when one is opened', async () => {
  const loaded: string[] = []
  const finding = (id: number, title: string, state: string) => ({
    id,
    state,
    level: 'high',
    content: {
      title,
      evidence: [{ label: 'Small ones', value: 2520, unit: 'count' }],
      why: 'Many files are slow.',
      advice: 'Compact the table.',
      command: null,
      limit: 'At least 10 files',
    },
    note: null,
    first_seen_at: '2026-12-01T10:00:00Z',
    resolved_at: null,
  })
  server.use(
    http.get('/api/tables/:id/findings', ({ params }) => {
      loaded.push(`${params.id as string}`)
      return HttpResponse.json({
        checked_at: '2026-12-01T10:00:00Z',
        unchecked: [],
        findings: [finding(1, 'Small files', 'open'), finding(2, 'Long log', 'dismissed')],
      })
    }),
  )
  dashboard = {
    ...EMPTY,
    tables: 4,
    levels: { low: 60, medium: 0, high: 2 },
    by_table: [
      { table_id: 3, table_name: 'sales.items', low: 0, medium: 0, high: 2 },
      { table_id: 1, table_name: 'sales.orders', low: 60, medium: 0, high: 0 },
    ],
    not_checked: [{ table_id: 2, table_name: 'sales.returns', reason: 'Access denied' }],
  }
  open('/findings')
  expect(
    await screen.findByText('62 open findings in 2 tables, the worst first.'),
  ).toBeInTheDocument()
  expect(screen.getByText(/^1 table was not checked/)).toBeInTheDocument()
  const names = screen.getAllByRole('heading', { level: 2 })
  expect(names.map((name) => name.textContent)).toEqual(['sales.items', 'sales.orders'])
  expect(screen.getByText('2 high')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Open the table sales.items' })).toHaveAttribute(
    'href',
    '/tables/3/findings',
  )
  expect(loaded).toEqual([])

  fireEvent.click(names[0])
  const shown = within(await screen.findByRole('article', { name: 'Small files' }))
  expect(shown.getByText('2,520')).toBeVisible()
  expect(shown.getByText(/Compact the table/)).toBeVisible()
  expect(screen.queryByText('Long log')).not.toBeInTheDocument()
  expect(loaded).toEqual(['3'])
})

test('the page of findings says so when there are none', async () => {
  dashboard = { ...EMPTY, tables: 1 }
  open('/findings')
  expect(await screen.findByText('None in the tables that were checked.')).toBeInTheDocument()
})

test('shows running tasks, and loads the findings again when one ends', async () => {
  dashboard = { ...EMPTY, tables: 1 }
  tasks = [TASK]
  open('/')
  expect(await screen.findByRole('region', { name: 'Running now' })).toBeInTheDocument()
  expect(await screen.findByText('Table changes in past 7 days', { selector: 'h2' })).toBeVisible()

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
