import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type { Finding, LibraryTable, TableFindings } from '@/api/types'
import TableDetail from '@/pages/TableDetail'
import { catchSaved } from './savedFiles'

class FakeSocket {
  close() {}
}

const TIME = '2026-12-30T12:00:00Z'
const TABLE = {
  id: 1,
  name: 'orders',
  source: { kind: 'path', path: 's3://lake/orders' },
  report: { result: 'readable', format: 'delta', problems: [], features: [] },
  reported_at: TIME,
  check_error: null,
  recreated_at: null,
  created_at: TIME,
} as unknown as LibraryTable

const COMMAND = 'OPTIMIZE delta.`s3://lake/orders`'

function finding(id: number, title: string, changes: Partial<Finding> = {}): Finding {
  return {
    id,
    rule: 'small_files',
    subject: '',
    level: 'medium',
    state: 'open',
    content: {
      title,
      evidence: [
        { label: 'Data files', value: 2520, unit: 'count' },
        { label: 'Usual size', value: 300_000, unit: 'bytes' },
        { label: 'Deleted', value: 0.299, unit: 'percent' },
        { label: 'Difference', value: 12.5, unit: 'times' },
        { label: 'Largest', value: 'day is empty', unit: 'text' },
      ],
      limit: 'At least 10 files',
      why: 'Every file has to be opened.',
      advice: 'Compact the table.',
      command: COMMAND,
    },
    note: null,
    first_seen_at: TIME,
    last_seen_at: TIME,
    resolved_at: null,
    ...changes,
  }
}

let shown: TableFindings
let sent: unknown[]
let answer: () => Response

const server = setupServer(
  http.get('/api/tables/1', () => HttpResponse.json(TABLE)),
  http.get('/api/tasks', () => HttpResponse.json([])),
  http.get('/api/tables/1/inspections', () => HttpResponse.json([])),
  http.get('/api/tables/1/findings', () => HttpResponse.json(shown)),
  http.patch('/api/findings/:id', async ({ request, params }) => {
    sent.push([params.id, await request.json()])
    return answer()
  }),
)

beforeAll(() => server.listen())
beforeEach(() => {
  vi.stubGlobal('WebSocket', FakeSocket)
  shown = { checked_at: TIME, unchecked: [], findings: [finding(5, 'Small files')] }
  sent = []
  answer = () => HttpResponse.json(shown.findings[0])
})
afterEach(() => {
  server.resetHandlers()
  vi.unstubAllGlobals()
})
afterAll(() => server.close())

function open() {
  const router = createMemoryRouter([{ path: '/tables/:id/:section?', element: <TableDetail /> }], {
    initialEntries: ['/tables/1/findings'],
  })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

test('an open finding shows its numbers, its limit and what to do', async () => {
  open()
  const card = within(await screen.findByRole('article', { name: 'Small files' }))
  expect(card.getByText('Medium')).toBeInTheDocument()
  for (const text of ['2,520', '300 KB', '29%', '12.5 times', 'day is empty', COMMAND]) {
    expect(card.getByText(text)).toBeInTheDocument()
  }
  expect(card.getByText('Limit: At least 10 files.')).toBeInTheDocument()
  expect(card.getByText(/Every file has to be opened/)).toBeInTheDocument()
})

test('the command can be copied, and says so when the browser refuses', async () => {
  const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error())
  vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
  open()
  const button = await screen.findByRole('button', { name: 'Copy for Spark' })
  fireEvent.click(button)
  expect(await screen.findByText('Copied')).toBeInTheDocument()
  expect(writeText).toHaveBeenCalledWith(COMMAND)
  fireEvent.click(button)
  expect(await screen.findByText(/did not allow it/)).toBeInTheDocument()
})

test('a command for Athena has its own button, and says how it differs', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
  const athena = { text: 'VACUUM sales.orders', note: 'It also deletes unused files.' }
  const { content } = shown.findings[0]
  shown.findings = [finding(5, 'Many old snapshots', { content: { ...content, athena } })]
  open()
  fireEvent.click(await screen.findByRole('button', { name: 'Copy for Athena' }))
  expect(writeText).toHaveBeenCalledWith('VACUUM sales.orders')
  expect(screen.getByText('It also deletes unused files.')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Copy for Spark' })).toBeVisible()
})

test('dismissing sends the note, and moves the finding', async () => {
  answer = () => {
    shown.findings = [finding(5, 'Small files', { state: 'dismissed', note: 'Tiny table' })]
    return HttpResponse.json(shown.findings[0])
  }
  open()
  fireEvent.click(await screen.findByRole('button', { name: 'Dismiss' }))
  fireEvent.change(screen.getByLabelText('Why, if you like'), { target: { value: 'Tiny table' } })
  fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
  expect(await screen.findByText('Your note: Tiny table')).toBeVisible()
  expect(sent).toEqual([['5', { dismissed: true, note: 'Tiny table' }]])
  expect(screen.getByText(/No open findings/)).toBeInTheDocument()

  answer = () => {
    shown.findings = [finding(5, 'Small files')]
    return HttpResponse.json(shown.findings[0])
  }
  fireEvent.click(screen.getByRole('heading', { name: 'Small files' }))
  fireEvent.click(screen.getByRole('button', { name: 'Restore' }))
  expect(await screen.findByText('Medium')).toBeInTheDocument()
  expect(sent[1]).toEqual(['5', { dismissed: false }])
})

test('a change that fails says why, and keeps the note', async () => {
  answer = () => HttpResponse.json({ detail: 'There is no such finding' }, { status: 404 })
  open()
  fireEvent.click(await screen.findByRole('button', { name: 'Dismiss' }))
  fireEvent.change(screen.getByLabelText('Why, if you like'), { target: { value: 'Tiny' } })
  fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('There is no such finding')
  expect(screen.getByLabelText('Why, if you like')).toHaveValue('Tiny')
})

test('a resolved finding keeps its numbers, without telling what to do', async () => {
  shown.findings = [finding(5, 'Small files', { state: 'resolved', resolved_at: TIME })]
  open()
  const card = within(await screen.findByRole('article', { name: 'Small files' }))
  expect(card.getByText(/resolved by/)).toBeVisible()
  expect(card.getByText('2,520')).not.toBeVisible()
  fireEvent.click(card.getByRole('heading'))
  expect(card.getByText('2,520')).toBeVisible()
  expect(card.queryByText(COMMAND)).not.toBeInTheDocument()
  expect(card.queryByRole('button')).not.toBeInTheDocument()
})

test('what could not be checked is not passed off as fine', async () => {
  shown = {
    checked_at: TIME,
    unchecked: [{ title: 'Small files', reason: 'The list of files could not be read' }],
    findings: [],
  }
  open()
  expect(
    await screen.findByText(/Small files: The list of files could not be read\./),
  ).toBeInTheDocument()
  expect(screen.queryByText(/No open findings/)).not.toBeInTheDocument()
})

test('before the first inspection there is nothing to say', async () => {
  shown = { checked_at: null, unchecked: [], findings: [] }
  open()
  expect(await screen.findByText(/No inspection has looked for problems yet/)).toBeInTheDocument()
})

test('the keyboard stays where it was', async () => {
  open()
  fireEvent.click(await screen.findByRole('button', { name: 'Dismiss' }))
  expect(screen.getByLabelText('Why, if you like')).toHaveFocus()
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(screen.getByRole('button', { name: 'Dismiss' })).toHaveFocus()

  // The finding moves to another group, and the keyboard goes with it.
  answer = () => {
    shown.findings = [finding(5, 'Small files', { state: 'dismissed' })]
    return HttpResponse.json(shown.findings[0])
  }
  fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
  fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
  expect(await screen.findByText('Dismissed', { selector: 'h2' })).toBeInTheDocument()
  expect(screen.getByRole('article', { name: 'Small files' })).toHaveFocus()

  for (const [name, other] of [
    ['Rename', 'Cancel'],
    ['Remove', 'Keep it'],
  ]) {
    fireEvent.click(screen.getByRole('button', { name }))
    fireEvent.click(screen.getByRole('button', { name: other }))
    expect(screen.getByRole('button', { name })).toHaveFocus()
  }
  expect(document.title).toBe('orders, findings · TableSleuth')
})

test('findings can be saved', async () => {
  open()
  const button = await screen.findByRole('button', { name: 'Save as CSV' })
  const saved = catchSaved()
  fireEvent.click(button)
  await waitFor(() => expect(saved).toHaveLength(1))
  expect(saved[0].name).toBe('orders-findings.csv')
  expect(saved[0].text).toContain('orders,Small files,')
})
