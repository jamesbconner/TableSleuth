import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test } from 'vitest'
import type {
  LibraryTable,
  RowChanges,
  RowsToRead,
  Snapshot,
  TableComparison,
  Task,
} from '@/api/types'
import { CompareRows } from '@/components/CompareRows'

const TABLE = {
  id: 1,
  source: { kind: 'path', path: 's3://lake/orders' },
  report: { location: 's3://lake/orders' },
} as unknown as LibraryTable

const TO_READ: RowsToRead = {
  files: 3,
  bytes: 12_000_000,
  every_file: false,
  times: 3,
  columns: ['id', 'name', 'amount'],
}

const FOUND: RowChanges = {
  added: 120,
  removed: 1,
  changed: 2,
  key: ['id'],
  columns: [
    { name: 'id', type: 'BIGINT', can_show: true },
    { name: 'name', type: 'VARCHAR', can_show: true },
    { name: 'amount', type: 'DOUBLE', can_show: true },
  ],
  more_columns: 0,
  not_compared: ['note'],
  added_rows: [['5', 'new', '1.5']],
  removed_rows: [['4', 'old', '2.5']],
  changed_rows: [
    { before: ['1', 'same', null], after: ['1', 'same', '3.5'], changed: [2] },
    { before: ['2', 'same', 'long…'], after: ['2', 'same', 'long…'], changed: [2] },
  ],
  changed_columns: [{ name: 'amount', rows: 2 }],
  every_file: false,
  read_at: '2027-01-02T12:00:00Z',
}

function task(status: Task['status'], message: string | null = null) {
  return {
    id: 8,
    status,
    progress_message: message,
    arguments: { key: '["id"]' },
  } as unknown as Task
}

let asked: unknown[]

const server = setupServer(
  http.get('/api/row-changes/8', () => HttpResponse.json(FOUND)),
  http.post('/api/tables/1/comparison/rows', async ({ request }) => {
    asked.push([new URL(request.url).search, await request.json()])
    return HttpResponse.json(task('pending'), { status: 202 })
  }),
)

beforeAll(() => server.listen())
beforeEach(() => (asked = []))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function show(toRead: RowsToRead | null = TO_READ, newest?: Task, inTable = true) {
  const comparison = {
    before: { snapshot_id: '7', in_table: inTable } as Snapshot,
    after: { snapshot_id: '9', in_table: true } as Snapshot,
    rows_to_read: toRead,
  } as TableComparison
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <CompareRows table={TABLE} comparison={comparison} task={newest} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }))

test('it says what it reads, and compares without a key', async () => {
  show()
  expect(
    screen.getByText(/This reads the 3 data files that differ, 12 MB, up to 3 times\./),
  ).toBeVisible()
  click('Compare the rows')
  await expect.poll(() => asked).toEqual([['?before=7&after=9', { key: [] }]])
})

test('columns can be chosen that identify a row', async () => {
  show()
  click('Columns that identify a row')
  expect(screen.queryByRole('button', { name: 'All' })).toBeNull()
  fireEvent.click(screen.getByRole('checkbox', { name: 'name' }))
  fireEvent.click(screen.getByRole('checkbox', { name: 'id' }))
  expect(screen.getByRole('button', { name: 'Identified by id, name' })).toBeVisible()
  fireEvent.click(screen.getByRole('checkbox', { name: 'amount' }))
  expect(screen.getByRole('checkbox', { name: 'amount' })).toBeChecked()
  fireEvent.click(screen.getByRole('checkbox', { name: 'amount' }))
  click('Compare the rows')
  await expect.poll(() => asked).toEqual([['?before=7&after=9', { key: ['id', 'name'] }]])
})

test('a large download is only made after asking', async () => {
  show({ ...TO_READ, bytes: 400_000_000, every_file: true })
  expect(screen.getByText(/This reads all 3 data files of both versions/)).toBeVisible()
  click('Compare the rows')
  expect(screen.getByText(/This reads up to 1.2 GB from S3/)).toBeVisible()
  expect(asked).toEqual([])
  click('Don’t read')
  expect(screen.queryByText(/from S3/)).toBeNull()
  click('Compare the rows')
  click('Read it')
  await expect.poll(() => asked.length).toBe(1)
})

test('the rows that were found', async () => {
  show(TO_READ, task('completed'))
  const fact = async (name: string) => (await screen.findByText(name)).nextSibling?.textContent
  expect(await fact('Added')).toBe('120')
  expect(await fact('Removed')).toBe('1')
  expect(await fact('Changed')).toBe('2')
  expect(await fact('A row is identified by')).toBe('id')
  expect(await fact('Only in one version')).toBe('note')
  expect(screen.getByRole('button', { name: 'Compare again' })).toBeVisible()
  // Chosen for the last comparison.
  expect(screen.getByRole('button', { name: 'Identified by id' })).toBeVisible()

  fireEvent.click(screen.getByText('Changed rows: 2'))
  const [head, ...rows] = within(screen.getByRole('region', { name: 'Changed rows' }))
    .getAllByRole('row')
    .map((row) => row.textContent)
  // Without "name", which is the same in both.
  expect(head).toBe('idamount')
  expect(rows).toEqual([
    '1Before: null → , after: 3.5',
    '2Before: long… → , after: long…Differs in a part not shown',
  ])
  fireEvent.click(screen.getByText('Added rows: some of 120'))
  const added = screen.getByRole('region', { name: 'Added rows' })
  expect(within(added).getAllByRole('row')[1]).toHaveTextContent('5new1.5')
  expect(screen.getByText('Removed rows: 1')).toBeVisible()
})

test('the same rows in other files', async () => {
  const same = { added: 0, removed: 0, changed: null, key: [], not_compared: [] }
  server.use(http.get('/api/row-changes/8', () => HttpResponse.json({ ...FOUND, ...same })))
  show(TO_READ, task('completed'))
  expect(await screen.findByText('Both versions have the same rows.')).toBeVisible()
  expect(screen.queryByText('Changed')).toBeNull()
})

test('why there are no rows', async () => {
  server.use(
    http.get('/api/row-changes/8', () =>
      HttpResponse.json({ detail: 'These rows are no longer kept' }, { status: 404 }),
    ),
  )
  show(TO_READ, task('completed'))
  expect(await screen.findByText('These rows are no longer kept.')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Compare the rows' })).toBeEnabled()
})

test('a comparison that failed', () => {
  show(TO_READ, task('failed', 'Several rows have the same values'))
  expect(
    screen.getByText('The rows could not be compared: Several rows have the same values.'),
  ).toBeVisible()
})

test.each([
  [null, true, /compare the files first/],
  [{ ...TO_READ, files: 0 }, true, /the same files, and so the same rows/],
  [TO_READ, false, /no longer has both versions/],
])('nothing to compare (%#)', (toRead, inTable, text) => {
  show(toRead, undefined, inTable)
  expect(screen.getByText(text)).toBeVisible()
  expect(screen.queryByRole('button')).toBeNull()
})
