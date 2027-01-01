import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test } from 'vitest'
import type { LibraryTable, Task, UnusedFiles as Result } from '@/api/types'
import { UnusedFiles } from '@/components/UnusedFiles'

const TABLE = {
  id: 1,
  name: 'orders',
  source: { kind: 'catalog', catalog: 'lake', namespace: ['shop'], table: 'orders' },
  report: { result: 'readable', format: 'iceberg', location: 's3://lake/orders' },
} as unknown as LibraryTable

const RESULT: Result = {
  table_uuid: 'a',
  checked_at: '2026-12-31T12:00:00Z',
  listed: 1200,
  files: 2,
  bytes: 3_000_000,
  wait_days: 3,
  recent: 0,
  elsewhere: 0,
  largest: [
    { path: 'data/lost.parquet', bytes: 2_000_000, written_at: '2026-12-01T12:00:00Z' },
    { path: 'metadata/lost-m0.avro', bytes: 1_000_000, written_at: '2026-12-01T12:00:00Z' },
  ],
  command: 'CALL lake.system.remove_orphan_files(table => shop.orders, dry_run => true)',
}

let result: Result | null
let kind: string
let started: number

const server = setupServer(
  http.get('/api/tables/1/unused-files', () => HttpResponse.json(result)),
  http.post('/api/tables/1/unused-files', () => {
    started += 1
    return HttpResponse.json({ id: 5 }, { status: 202 })
  }),
  http.get('/api/catalogs', () => HttpResponse.json([{ name: 'lake', kind }])),
)

beforeAll(() => server.listen())
beforeEach(() => {
  result = RESULT
  kind = 'glue'
  started = 0
})
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function show(table = TABLE, task?: Partial<Task>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <UnusedFiles table={table} task={task as Task | undefined} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

test('lists the files, and a command that deletes nothing', async () => {
  show()
  expect(await screen.findByText('Nothing uses 2 files, 3 MB in all.')).toBeInTheDocument()
  expect(screen.getByRole('row', { name: /data\/lost.parquet/ })).toHaveTextContent('2 MB')
  expect(screen.getByText(RESULT.command!)).toBeInTheDocument()
  expect(screen.getByText(/A deleted file can’t be brought back/)).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'The files' })).toBeInTheDocument()
})

test('says what was left out', async () => {
  result = { ...RESULT, files: 5000, recent: 1, elsewhere: 3, command: null }
  show()
  expect(await screen.findByRole('heading', { name: 'The largest 2' })).toBeInTheDocument()
  expect(screen.getByText(/1 file less than 3 days old may be from a write/)).toBeInTheDocument()
  expect(screen.getByText(/also uses 3 files outside its folder/)).toBeInTheDocument()
  expect(screen.queryByText('Copy for Spark')).not.toBeInTheDocument()
  expect(screen.getByText('remove_orphan_files')).toBeInTheDocument()
})

test('shows neither a table nor a command when all files are in use', async () => {
  result = { ...RESULT, files: 0, bytes: 0, largest: [] }
  show()
  expect(await screen.findByText(/Every file that is old enough/)).toBeInTheDocument()
  expect(screen.queryByRole('table')).not.toBeInTheDocument()
  expect(screen.queryByText(/dry_run/)).not.toBeInTheDocument()
})

test('starts only when asked', async () => {
  result = null
  show()
  const button = await screen.findByRole('button', { name: 'Look for unused files' })
  expect(started).toBe(0)
  fireEvent.click(button)
  await expect.poll(() => started).toBe(1)
})

test('gives the reason instead of an earlier list', async () => {
  show(TABLE, { status: 'failed', progress_message: 'Another table is in the same folder' })
  expect(await screen.findByText(/Another table is in the same folder/)).toBeInTheDocument()
  // The earlier list has arrived when the button changes.
  expect(await screen.findByRole('button', { name: 'Look again' })).toBeEnabled()
  expect(screen.queryByText(/Nothing uses/)).not.toBeInTheDocument()
})

test('is not offered for S3 Tables', async () => {
  kind = 's3tables'
  show()
  expect(await screen.findByText(/S3 Tables doesn’t show single files/)).toBeInTheDocument()
  expect(screen.queryByRole('button')).not.toBeInTheDocument()
})

test('warns that VACUUM also deletes what older versions need', async () => {
  const command = 'VACUUM delta.`/data/orders` DRY RUN'
  result = { ...RESULT, wait_days: 7, recent: 2, command }
  const report = { ...TABLE.report, format: 'delta' as const }
  show({ ...TABLE, source: { kind: 'path', path: '/data/orders' }, report })
  expect(screen.getByRole('link', { name: 'findings' })).toHaveAttribute(
    'href',
    '/tables/1/findings',
  )
  expect(await screen.findByText(command)).toBeInTheDocument()
  expect(screen.getByText(/2 files less than 7 days old/)).toBeInTheDocument()
  expect(screen.getByText(/You can’t go back to those versions/)).toBeInTheDocument()
  expect(screen.queryByText(/dry_run/)).not.toBeInTheDocument()
})

test('names VACUUM when there is no command', async () => {
  result = { ...RESULT, command: null }
  show({ ...TABLE, report: { ...TABLE.report, format: 'delta' } })
  expect(await screen.findByText('VACUUM')).toBeInTheDocument()
  expect(screen.getByText('DRY RUN')).toBeInTheDocument()
})
