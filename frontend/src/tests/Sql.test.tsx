import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { ConsoleRequest, ConsoleState } from '@/api/types'
import { NavBar } from '@/components/NavBar'
import Sql from '@/pages/Sql'
import { ThemeProvider } from '@/stores/theme'

vi.mock('@/api/taskUpdates', () => ({ listenForTaskUpdates: () => () => undefined }))

const table = (id: number, name: string, path: string) => ({
  id,
  name,
  source: { kind: 'path', path },
  report: { result: 'readable', format: 'iceberg', problems: [], features: [] },
})
const snapshot = (id: string, current: boolean) => ({
  snapshot_id: id,
  committed_at: '2026-12-01T12:00:00Z',
  is_current: current,
  in_table: id !== '5',
  bytes: 2_000_000_000,
})
const result = {
  columns: [
    { name: 'id', type: 'BIGINT', can_show: true },
    { name: 'note', type: 'VARCHAR', can_show: true },
  ],
  more_columns: 0,
  rows: [
    ['1', 'a "b", c'],
    ['2', null],
  ],
  read_at: '2026-12-31T12:00:00Z',
  more_rows: true,
  seconds: 0.5,
  error: null as string | null,
}

let state: ConsoleState
let sent: ConsoleRequest[]
let status: string
let answer: typeof result | null
let refusal: string | null

const task = () => ({
  id: 70,
  task_type: 'run_query',
  arguments: { query_id: '7' },
  status,
  progress_message: status === 'failed' ? 'Stopped after 120 seconds' : 'Done',
  progress_current: 0,
  progress_total: 0,
})

const server = setupServer(
  http.get('/api/console', () => HttpResponse.json(state)),
  http.get('/api/tables', () =>
    HttpResponse.json([table(1, 'sales.orders', '/lake/o'), table(2, 'old.orders', 's3://lake/o')]),
  ),
  http.get('/api/tables/:id/snapshots', () =>
    HttpResponse.json({
      total: 3,
      unread: 0,
      snapshots: [snapshot('9', true), snapshot('8', false), snapshot('5', false)],
    }),
  ),
  http.get('/api/tasks', () => HttpResponse.json(sent.length > 0 ? [task()] : [])),
  http.post('/api/console/queries', async ({ request }) => {
    if (refusal) return HttpResponse.json({ detail: refusal }, { status: 422 })
    sent.push((await request.json()) as ConsoleRequest)
    return HttpResponse.json(task(), { status: 202 })
  }),
  http.get('/api/console/results/70', () =>
    answer
      ? HttpResponse.json(answer)
      : HttpResponse.json({ detail: 'These rows are no longer kept' }, { status: 404 }),
  ),
)

beforeAll(() => server.listen())
beforeEach(() => {
  state = { enabled: true, rows: 1000, seconds: 120, queries: [] }
  sent = []
  status = 'completed'
  answer = { ...result }
  refusal = null
  window.scrollTo = vi.fn()
})
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <MemoryRouter>
          <NavBar />
          <Sql />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

function change(element: HTMLElement, value: string) {
  fireEvent.change(element, { target: { value } })
}

async function write(sql: string) {
  change(await screen.findByLabelText('Query'), sql)
}

test('says how to turn it on, and is not in the menu before that', async () => {
  state.enabled = false
  show()
  expect(await screen.findByText('SQL_CONSOLE=true')).toBeInTheDocument()
  expect(screen.queryByLabelText('Query')).not.toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'SQL' })).not.toBeInTheDocument()
})

test('runs a query on two versions of a table, and saves the rows', async () => {
  show()
  const add = await screen.findByLabelText('Add a table')
  expect(await screen.findByRole('link', { name: 'SQL' })).toBeInTheDocument()
  change(add, '1')
  change(add, '1')
  const versions = await screen.findAllByLabelText('Version')
  await waitFor(() => expect(versions[1]).toHaveValue('9'))
  // One that the table no longer has can't be chosen.
  expect(within(versions[1]).queryByText(/\(5\)/)).not.toBeInTheDocument()
  change(versions[1], '8')
  await write('SELECT 1')
  fireEvent.click(screen.getByRole('button', { name: 'Run' }))

  const rows = await screen.findByRole('region', { name: 'Result of the query' })
  expect(within(rows).getByText('a "b", c')).toBeInTheDocument()
  expect(screen.getByText(/There are more rows than these 2/)).toBeInTheDocument()
  expect(sent).toEqual([
    {
      sql: 'SELECT 1',
      tables: [
        { name: 'orders', table_id: 1, snapshot_id: '9' },
        { name: 'orders_2', table_id: 1, snapshot_id: '8' },
      ],
    },
  ])

  let saved: Blob | undefined
  URL.createObjectURL = (blob) => {
    saved = blob as Blob
    return 'blob:x'
  }
  URL.revokeObjectURL = vi.fn()
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
  fireEvent.click(screen.getByRole('button', { name: 'Save as CSV' }))
  expect(click).toHaveBeenCalledOnce()
  expect(saved?.type).toContain('text/csv')
  click.mockRestore()
})

test('asks before a large download', async () => {
  show()
  change(await screen.findByLabelText('Add a table'), '2')
  await waitFor(() => expect(screen.getByLabelText('Version')).toHaveValue('9'))
  await write('SELECT 1')
  fireEvent.click(screen.getByRole('button', { name: 'Run' }))
  expect(await screen.findByText(/This reads up to 2 GB from S3/)).toBeInTheDocument()
  expect(sent).toEqual([])
  fireEvent.click(screen.getByRole('button', { name: 'Read it' }))
  await waitFor(() => expect(sent).toHaveLength(1))
})

test('names that can not be used', async () => {
  show()
  change(await screen.findByLabelText('Add a table'), '1')
  await write('SELECT 1')
  await waitFor(() => expect(screen.getByRole('button', { name: 'Run' })).toBeEnabled())
  change(screen.getByLabelText('Name in the query'), 'orders x')
  expect(screen.getByText(/only letters, digits and underscores/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Run' })).toBeDisabled()
})

test('says why a query was refused', async () => {
  refusal = 'The function read_text() is not allowed here'
  show()
  await write('SELECT 1')
  fireEvent.click(screen.getByRole('button', { name: 'Run' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Not run: The function read_text()')
})

test('shows what DuckDB said, or why it stopped', async () => {
  status = 'failed'
  answer = { ...result, rows: [], columns: [], error: 'Binder Error: no such column' }
  show()
  await write('SELECT 1')
  fireEvent.keyDown(screen.getByLabelText('Query'), { key: 'Enter', ctrlKey: true })
  expect(await screen.findByText('Binder Error: no such column')).toBeInTheDocument()
})

test('says that a query took too long', async () => {
  status = 'failed'
  answer = null
  show()
  await write('SELECT 1')
  fireEvent.click(screen.getByRole('button', { name: 'Run' }))
  expect(await screen.findByText(/Stopped after 120 seconds/)).toBeInTheDocument()
})

test('brings back an earlier query', async () => {
  state.queries = [
    {
      id: 7,
      sql: 'SELECT 42',
      tables: [{ name: 'o', table_id: 1, snapshot_id: '8' }],
      created_at: '2026-12-31T12:00:00Z',
    },
  ]
  show()
  fireEvent.click(await screen.findByRole('button', { name: /SELECT 42/ }))
  expect(screen.getByLabelText('Query')).toHaveValue('SELECT 42')
  expect(screen.getByLabelText('Name in the query')).toHaveValue('o')
  await waitFor(() => expect(screen.getByLabelText('Version')).toHaveValue('8'))
  expect(await screen.findByText(/no longer kept/)).toBeInTheDocument()
})
