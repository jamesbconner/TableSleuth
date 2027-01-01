import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { Task } from '@/api/types'
import Tasks from '@/pages/Tasks'

class FakeSocket {
  static readonly OPEN = 1
  static all: FakeSocket[] = []
  readyState = 0
  onopen?: () => void
  onmessage?: () => void
  onclose?: () => void
  close = vi.fn()

  constructor(readonly url: string) {
    FakeSocket.all.push(this)
  }

  open() {
    this.readyState = 1
    this.onopen?.()
  }
}

function task(changes: Partial<Task> = {}): Task {
  return {
    id: 1,
    task_type: 'test',
    table_id: null,
    table_name: null,
    arguments: {},
    status: 'running',
    progress_current: 5,
    progress_total: 20,
    progress_message: 'Step 5 of 20',
    result_summary: null,
    created_at: '2026-12-30T12:00:00Z',
    completed_at: null,
    ...changes,
  }
}

let tasks: Task[]
let asked: string[]
const server = setupServer(
  http.get('/api/tasks/search', ({ request }) => {
    const query = new URL(request.url).searchParams
    asked.push(query.toString())
    const found = tasks.filter(
      (each) =>
        each.status === (query.get('status') ?? each.status) &&
        each.task_type === (query.get('task_type') ?? each.task_type),
    )
    const offset = Number(query.get('offset'))
    return HttpResponse.json({
      total: found.length,
      tasks: found.slice(offset, offset + Number(query.get('limit'))),
    })
  }),
  http.get('/api/tasks/1', () =>
    HttpResponse.json({
      ...tasks[0],
      event_log: [{ time: '2026-12-30T12:00:01Z', level: 'info', message: 'Counting to 20' }],
    }),
  ),
  http.post('/api/tasks/test', () => {
    tasks = [task({ status: 'pending', progress_total: 0 })]
    return HttpResponse.json(tasks[0], { status: 202 })
  }),
  http.post('/api/tasks/1/cancel', () => {
    tasks = [task({ status: 'completed' })]
    return HttpResponse.json({ detail: 'This task has already finished' }, { status: 409 })
  }),
  http.delete('/api/tasks/1', () => {
    tasks = []
    return new HttpResponse(null, { status: 204 })
  }),
)

beforeAll(() => server.listen())
beforeEach(() => {
  tasks = [task()]
  asked = []
  FakeSocket.all = []
  vi.stubGlobal('WebSocket', FakeSocket)
})
afterEach(() => {
  vi.unstubAllGlobals()
  server.resetHandlers()
})
afterAll(() => server.close())

function show(address = '/tasks') {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={[address]}>
        <Tasks />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

test('an update from the server refreshes the progress', async () => {
  show()
  const progress = await screen.findByRole('progressbar')
  expect(progress).toHaveAttribute('value', '5')

  act(() => FakeSocket.all[0].open())
  tasks = [task({ progress_current: 9 })]
  act(() => FakeSocket.all[0].onmessage?.())
  await waitFor(() => expect(progress).toHaveAttribute('value', '9'))
})

test('a lost connection is made again, and closed with the page', async () => {
  const { unmount } = show()
  await screen.findByText('Running', { selector: 'span' })
  act(() => FakeSocket.all[0].onclose?.())
  await waitFor(() => expect(FakeSocket.all).toHaveLength(2), { timeout: 3_000 })

  act(() => FakeSocket.all[1].open())
  unmount()
  expect(FakeSocket.all[1].close).toHaveBeenCalled()
  FakeSocket.all[1].onclose?.()
  await new Promise((resolve) => setTimeout(resolve, 1_200))
  expect(FakeSocket.all).toHaveLength(2)
})

test('a test task can be started from an empty list', async () => {
  tasks = []
  show()
  expect(await screen.findByText(/No tasks yet/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Run a test task' }))
  expect(await screen.findByText('Waiting', { selector: 'span' })).toBeInTheDocument()
  expect(screen.queryByRole('progressbar')).not.toBeInTheDocument()
})

test('a task about a table links to it', async () => {
  tasks = [task({ task_type: 'inspect', table_id: 7, table_name: 'sales.orders' })]
  show()
  const card = within(await screen.findByRole('listitem', { name: 'Inspection 1' }))
  expect(card.getByRole('link', { name: 'sales.orders' })).toHaveAttribute('href', '/tables/7')
})

test('the log opens on request', async () => {
  show()
  const card = within(await screen.findByRole('listitem', { name: 'Test task 1' }))
  fireEvent.click(card.getByRole('button', { name: 'Show log' }))
  expect(await card.findByText('Counting to 20')).toBeInTheDocument()
})

test('a finished task takes one line, and a failed one says why', async () => {
  const over = { completed_at: '2026-12-30T12:01:00Z', progress_message: 'Read 37 files' }
  tasks = [
    task({ status: 'completed', ...over }),
    task({ id: 2, status: 'failed', ...over, progress_message: 'Access denied' }),
  ]
  show()
  const short = within(await screen.findByRole('listitem', { name: 'Test task 1' }))
  expect(short.getByText('Completed')).toBeInTheDocument()
  expect(short.queryByText(/Read 37 files/)).not.toBeInTheDocument()
  expect(screen.getByRole('listitem', { name: 'Test task 2' })).toHaveTextContent('Access denied')
  expect(screen.getAllByRole('progressbar')).toHaveLength(1)

  fireEvent.click(short.getByRole('button', { name: 'Show log' }))
  expect(short.getByText(/Read 37 files/)).toBeInTheDocument()
  expect(await short.findByText('Counting to 20')).toBeInTheDocument()
})

test('cancelling a task that has just finished explains why and shows its state', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
  expect(await screen.findByText('This task has already finished')).toBeInTheDocument()

  fireEvent.click(await screen.findByRole('button', { name: 'Delete' }))
  expect(await screen.findByText(/No tasks yet/)).toBeInTheDocument()
})

test('tasks are filtered by kind and state', async () => {
  const over = { completed_at: '2026-12-30T12:01:00Z' }
  tasks = [
    task({ id: 1, status: 'failed', ...over }),
    task({ id: 2, task_type: 'inspect', status: 'failed', ...over }),
    task({ id: 3, task_type: 'inspect', status: 'completed', ...over }),
  ]
  show('/tasks?page=2')
  const names = () => screen.queryAllByRole('listitem').map((each) => each.ariaLabel)
  fireEvent.change(await screen.findByRole('combobox', { name: 'Kind of task' }), {
    target: { value: 'inspect' },
  })
  // A filter starts at the first page again.
  await waitFor(() => expect(names()).toEqual(['Inspection 2', 'Inspection 3']))
  fireEvent.change(screen.getByRole('combobox', { name: 'State' }), {
    target: { value: 'failed' },
  })
  await waitFor(() => expect(names()).toEqual(['Inspection 2']))
  expect(screen.getByRole('status')).toHaveTextContent('1 task')
  fireEvent.change(screen.getByRole('combobox', { name: 'State' }), {
    target: { value: 'cancelled' },
  })
  expect(await screen.findByText('No task matches.')).toBeInTheDocument()

  // A filter must not hide the task that was just started.
  fireEvent.click(screen.getByRole('button', { name: 'Run a test task' }))
  expect(await screen.findByRole('listitem', { name: 'Test task 1' })).toBeInTheDocument()
  expect(screen.getByRole('combobox', { name: 'State' })).toHaveValue('')
})

test('tasks come in pages', async () => {
  tasks = Array.from({ length: 30 }, (_, index) => task({ id: 30 - index }))
  show('/tasks?status=nonsense')
  expect(await screen.findByText('Page 1 of 2')).toBeInTheDocument()
  // The server would refuse it.
  expect(asked[0]).not.toContain('nonsense')
  expect(screen.getAllByRole('listitem')).toHaveLength(25)
  expect(screen.getByText('30 tasks')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Previous' })).not.toBeInTheDocument()

  fireEvent.click(screen.getByRole('link', { name: 'Next' }))
  expect(await screen.findByRole('listitem', { name: 'Test task 5' })).toBeInTheDocument()
  expect(screen.getAllByRole('listitem')).toHaveLength(5)
  expect(screen.queryByRole('link', { name: 'Next' })).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Previous' })).toBeInTheDocument()
})
