import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type {
  ColumnSearches,
  LibraryTable,
  SchemaStep,
  TableDetails,
  TableSchema,
} from '@/api/types'
import TableDetail from '@/pages/TableDetail'
import { formatDuration } from '@/utils/format'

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

const REF = { max_age_ms: null, min_snapshots: null, max_snapshot_age_ms: null }
const COLUMN = { id: null, nested: false, required: false, comment: null, default: null }
const TIME = '2026-12-30T12:00:00Z'

function step(when: SchemaStep['when'], snapshot: string, ...changes: SchemaStep['changes']) {
  return { when, snapshot_id: snapshot, committed_at: TIME, changes }
}

let schema: TableSchema
let older: TableSchema['columns'] | null
let totals: string
let details: TableDetails | null
let searches: ColumnSearches | null

const server = setupServer(
  http.get('/api/tables/1', () => HttpResponse.json(TABLE)),
  http.get('/api/tasks', () => HttpResponse.json([])),
  http.get('/api/tables/1/inspections', () => HttpResponse.json([{ finished_at: TIME }])),
  http.get('/api/tables/1/schema', () => HttpResponse.json(schema)),
  http.get('/api/tables/1/snapshots/:version/schema', ({ params }) =>
    params.version === '9'
      ? HttpResponse.json({ detail: 'There is no such snapshot' }, { status: 404 })
      : HttpResponse.json({
          snapshot: {
            snapshot_id: params.version,
            committed_at: TIME,
            in_table: true,
            is_current: false,
            totals,
          },
          columns: older,
        }),
  ),
  http.get('/api/tables/1/snapshots/:version/searches', () => HttpResponse.json(searches)),
  http.get('/api/tables/1/details', () => HttpResponse.json(details)),
  http.get('/api/tables/1/snapshots', () =>
    HttpResponse.json({
      total: 2,
      unread: 0,
      snapshots: ['8', '7'].map((id) => ({
        snapshot_id: id,
        committed_at: TIME,
        operation: 'append',
        totals: 'known',
        in_table: true,
        is_current: id === '8',
      })),
    }),
  ),
)

beforeAll(() => server.listen())
beforeEach(() => {
  vi.stubGlobal('WebSocket', FakeSocket)
  older = [{ ...COLUMN, path: 'note', type: 'string' }]
  totals = 'known'
  searches = null
  schema = {
    columns: [
      { ...COLUMN, path: 'id', type: 'long', required: true },
      { ...COLUMN, path: 'address', type: 'struct', comment: 'Where to send it' },
      { ...COLUMN, path: 'address.city', type: 'string', default: '' },
    ],
    steps: [
      step(
        'after',
        '8',
        { kind: 'renamed', column: 'address.city', before: 'address.town', after: 'address.city' },
        { kind: 'type', column: 'id', before: 'int', after: 'long' },
      ),
      step('by', '7', { kind: 'dropped', column: 'note', before: 'string', after: null }),
      step('in', '6'),
      step('first', '1'),
    ],
  }
  details = {
    refs: [
      { ...REF, name: 'main', kind: 'branch', snapshot_id: '8' },
      { ...REF, name: 'audit', kind: 'branch', snapshot_id: '8', min_snapshots: 3 },
      { ...REF, name: 'june', kind: 'tag', snapshot_id: '7', max_age_ms: 864e5 * 30 },
    ],
    properties: { owner: 'me' },
    partitioned_by: ['day(at)'],
    sorted_by: [],
  }
})
afterEach(() => {
  vi.unstubAllGlobals()
  server.resetHandlers()
})
afterAll(() => server.close())

function show(section = '') {
  const router = createMemoryRouter([{ path: '/tables/:id/:section?', element: <TableDetail /> }], {
    initialEntries: [`/tables/1${section}`],
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

test('columns can be filtered', async () => {
  show('/schema')
  const names = () => screen.getAllByRole('rowheader').map((each) => each.textContent)
  const box = await screen.findByRole('searchbox', { name: 'Filter columns' })
  expect(names()).toEqual(['id', 'addressWhere to send it', 'address.city'])
  expect(screen.getAllByRole('cell').map((each) => each.textContent)).toEqual([
    'longrequired',
    'struct',
    'stringdefault empty text',
  ])
  fireEvent.change(box, { target: { value: 'SEND' } })
  expect(names()).toEqual(['addressWhere to send it'])
  expect(screen.getByRole('status')).toHaveTextContent('1 of 3 match')
})

test('field ids are shown when there are any', async () => {
  schema.columns = [
    { ...COLUMN, id: 4, path: 'id', type: 'long' },
    { ...COLUMN, path: 'new', type: 'long' },
  ]
  show('/schema')
  expect(await screen.findByRole('columnheader', { name: 'Field id' })).toBeVisible()
  expect(screen.getByRole('row', { name: 'id long 4' })).toBeVisible()
})

test('the columns of another version can be chosen, and those of the table again', async () => {
  show('/schema')
  const chooser = () => screen.findByRole('combobox', { name: 'Snapshot' })
  expect(await chooser()).toHaveDisplayValue('The table now')
  expect(screen.queryByRole('columnheader', { name: 'Field id' })).toBeNull()
  fireEvent.change(await chooser(), { target: { value: '7' } })
  expect(await screen.findByRole('rowheader', { name: 'note' })).toBeVisible()
  const section = screen.getByRole('region', { name: 'Columns of snapshot 7' })
  expect(within(section).getAllByRole('rowheader')).toHaveLength(1)
  expect(screen.getByRole('region', { name: /^Changes/ })).toBeVisible()
  fireEvent.change(await chooser(), { target: { value: '' } })
  expect(await screen.findByRole('rowheader', { name: 'id' })).toBeVisible()
})

test('columns that are not known are not guessed', async () => {
  older = null
  show('/schema?version=7')
  expect(await screen.findByText('The columns of this version are not known.')).toBeVisible()
})

test('a version that was not read says where that can be done', async () => {
  older = null
  totals = 'not_read'
  show('/schema?version=7')
  const link = await screen.findByRole('link', { name: 'The history' })
  expect(link).toHaveAttribute('href', '/tables/1/history')
})

test('an unknown version says so', async () => {
  show('/schema?version=9')
  expect(await screen.findByText('There is no such snapshot.')).toBeVisible()
})

test('each change says when it happened, and no more than is known', async () => {
  show('/schema')
  const [list] = await screen.findAllByRole('list')
  const [after, by, unknown, first] = [...list.children].map((each) => each as HTMLElement)
  expect(after).toHaveTextContent(/^After8.*still has the older schema/)
  expect(after).toHaveTextContent('address.city renamed from address.town')
  expect(after).toHaveTextContent('id changed from int to long')
  expect(within(after).getByRole('link')).toHaveAttribute('href', '/tables/1/files?version=8')
  expect(by).toHaveTextContent(/^By7.*can have changed earlier.*note dropped, was string/)
  expect(unknown).toHaveTextContent('Changed in a way that TableSleuth doesn’t describe')
  expect(first).toHaveTextContent(/^First version1/)
  expect(first).not.toHaveTextContent('Changed')
})

test('a table without a schema yet says what to do', async () => {
  schema = { columns: [], steps: [] }
  show('/schema')
  expect(await screen.findByText(/Inspect the table to read it/)).toBeVisible()
})

test('the overview shows branches, tags, layout and properties', async () => {
  show()
  const refs = await screen.findByRole('region', { name: 'Branches and tags' })
  const items = within(refs).getAllByRole('listitem')
  expect(items.map((each) => each.textContent)).toEqual([
    'mainBranch8',
    'auditBranch8Keeps at least 3 snapshots.',
    'juneTag7Kept for 30 days.',
  ])
  const layout = screen.getByRole('region', { name: 'Layout and properties' })
  expect(layout).toHaveTextContent('Partitioned byday(at)ownerme')
})

test('the overview says which snapshots have statistics', async () => {
  const layout = { refs: [], properties: {}, partitioned_by: [], sorted_by: [] }
  details = { ...layout, statistics: [{ kind: 'columns', snapshot_id: '7', bytes: 2048 }] }
  show()
  const link = await screen.findByRole('link', { name: '7' })
  expect(link).toHaveAttribute('href', '/tables/1/files?version=7')
  expect(link.parentElement).toHaveTextContent('Columns of 7, 2.05 KB')
})

test('a table without statistics files says so', async () => {
  details = { refs: [], properties: {}, partitioned_by: [], sorted_by: [], statistics: [] }
  show()
  expect(await screen.findByText(/Some engines use them to plan joins/)).toBeVisible()
})

test('a Delta table has no part for branches', async () => {
  details = { refs: [], properties: {}, partitioned_by: [], sorted_by: [] }
  show()
  expect(await screen.findByText('Nothing')).toBeVisible()
  expect(screen.queryByText('Statistics files')).toBeNull()
  expect(screen.queryByRole('region', { name: 'Branches and tags' })).toBeNull()
})

const UPKEEP = {
  commits_since_checkpoint: 4,
  old_files: 24,
  old_bytes: 57_000,
  expired_files: 0,
  expired_bytes: 0,
  problem: null,
}

test.each([
  [{}, 'At least 24, 57 KB. VACUUM would delete none of them yet.', '4, which'],
  [{ expired_files: 3, expired_bytes: 2000 }, 'would delete 3 of them now, 2 KB.', '4, which'],
  [{ old_files: 0, old_bytes: 0, commits_since_checkpoint: 0 }, 'None that the log', '0'],
  [{ old_files: null, old_bytes: null, problem: 'No access' }, 'Unknown. No access.', '4,'],
])('what changes left behind is shown: %j', async (changes, files, commits) => {
  details = {
    ...{ refs: [], properties: {}, partitioned_by: [], sorted_by: [] },
    upkeep: { ...UPKEEP, ...changes },
  }
  show()
  const region = await screen.findByRole('region', { name: 'Left behind by changes' })
  expect(region).toHaveTextContent(files)
  expect(region).toHaveTextContent(`Commits since the last checkpoint${commits}`)
})

test.each([
  [{}, '48, 70 KB, which the current one doesn’t need. Expiring old snapshots would delete 3 of'],
  [{ expired_files: 0 }, 'would delete none of them yet.'],
  [{ expired_files: null, problem: 'AWS said no' }, 'can be deleted now is unknown. AWS said no.'],
  [{ old_files: 0, old_bytes: 0 }, 'None that the current one lacks'],
  [{ old_files: null, problem: 'There are too many' }, 'Unknown. There are too many.'],
])('what old snapshots of an Iceberg table hold is shown: %j', async (changes, files) => {
  const old = { old_files: 48, old_bytes: 70_000, expired_files: 3, expired_bytes: 2000 }
  details = {
    ...{ refs: [], properties: {}, partitioned_by: [], sorted_by: [] },
    upkeep: { commits_since_checkpoint: null, problem: null, ...old, ...changes },
  }
  show()
  const region = await screen.findByRole('region', { name: 'Left behind by changes' })
  expect(region).toHaveTextContent(files)
  expect(region).not.toHaveTextContent('checkpoint')
})

test('a table inspected before this was kept asks for another inspection', async () => {
  details = null
  show()
  expect(await screen.findByText(/Inspect the table again/)).toBeVisible()
})

test('the history marks what a branch or tag points to', async () => {
  show('/history')
  expect(await screen.findByText('Tag june')).toBeVisible()
  const [, current, older] = screen.getAllByRole('row')
  expect(current).toHaveTextContent('CurrentBranch mainBranch audit')
  expect(older).toHaveTextContent('Tag june')
  expect(older).not.toHaveTextContent('Branch')
})

test.each([
  [864e5, '1 day'],
  [36e5 * 36, '36 hours'],
  [1500, '1,500 milliseconds'],
])('%d ms is %s', (ms, expected) => {
  expect(formatDuration(ms)).toBe(expected)
})

/** The paths of the columns, in the order in which they are shown. */
async function order() {
  const table = await screen.findByRole('table')
  return within(table)
    .getAllByRole('rowheader')
    .map((each) => each.textContent)
}

test('the columns that are fast to search can come first', async () => {
  const search = { id: null, bytes: null, files: 38, part: 1, without_limits: 0 }
  schema.columns = ['other', 'id', 'empty', 'address', 'tags', 'note'].map((path) => ({
    ...COLUMN,
    path,
    type: 'x',
  }))
  searches = {
    files: 38,
    left_out: 0,
    columns: [
      { ...search, path: 'other', bytes: 100, without_limits: 5 },
      { ...search, path: 'id', files: 2.13, part: 0.056, bytes: 3000 },
      { ...search, path: 'empty', files: 0, part: 0 },
      { ...search, path: 'tags', files: null, part: null, without_limits: null },
      { ...search, path: 'note', files: 12, part: 0.3, bytes: 200 },
    ],
  }
  show('/schema')
  const row = async (name: string) =>
    within(await screen.findByRole('rowheader', { name }))
      .getByText(name)
      .closest('tr')
  fireEvent.click(await screen.findByRole('button', { name: 'Files to open' }))
  expect(await order()).toEqual(['id', 'note', 'other', 'empty', 'address', 'tags'])
  expect(await row('id')).toHaveTextContent('2.1 of 385.6% of the data3 KB')
  expect(await row('other')).toHaveTextContent('38 of 38100% of the data5 without limits')
  expect(await row('empty')).toHaveTextContent('only has nulls')
  expect(await row('tags')).toHaveTextContent('Unknown')
  expect(await row('address')).not.toHaveTextContent('Unknown')

  fireEvent.click(screen.getByRole('button', { name: 'Size' }))
  expect((await order()).slice(0, 3)).toEqual(['id', 'note', 'other'])
  fireEvent.click(screen.getByRole('button', { name: 'Column' }))
  expect((await order())[0]).toBe('other')
})

test('a column that was renamed since is found by its id, and some can be left out', async () => {
  schema.columns = [{ ...COLUMN, id: 4, path: 'new', type: 'long' }]
  const column = { id: 4, path: 'old', bytes: null, files: 250.4, part: 0.0001, without_limits: 0 }
  searches = { files: 1000, left_out: 7, columns: [column] }
  show('/schema')
  const row = (await screen.findByText('250')).closest('tr')
  expect(row).toHaveTextContent('newlong4250 of 1,000less than 0.1% of the data')
  expect(screen.getByText(/unknown for 7 more/)).toBeVisible()
  // Delta doesn't say how large a column is.
  expect(screen.queryByRole('button', { name: 'Size' })).toBeNull()
})

test('an older version says how to find out what searches open', async () => {
  show('/schema?version=7')
  const link = await screen.findByRole('link', { name: 'list the files of this version' })
  expect(link).toHaveAttribute('href', '/tables/1/files?version=7')
  expect(screen.queryByText(/Files to open/)).toBeNull()
})
