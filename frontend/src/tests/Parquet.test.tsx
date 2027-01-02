import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test } from 'vitest'
import type {
  HiveTable,
  ParquetColumn,
  ParquetFile,
  ParquetFiles as FilesBelow,
  ParquetFolder,
} from '@/api/types'
import AddTable from '@/pages/AddTable'
import ParquetFiles from '@/pages/ParquetFiles'

function column(path: string, changes: Partial<ParquetColumn> = {}): ParquetColumn {
  return {
    path,
    type: 'INT64',
    physical_type: 'INT64',
    values: 30,
    nulls: 0,
    smallest: '1',
    largest: '9',
    bytes: 250,
    unpacked_bytes: 500,
    compression: ['ZSTD'],
    encodings: ['PLAIN'],
    page_index: 0,
    bloom_filter: 0,
    shapes: null,
    definition_level: 1,
    repetition_level: 0,
    places: null,
    ...changes,
  }
}

const FILE: ParquetFile = {
  kind: 'file',
  path: 's3://lake/t/a.parquet',
  bytes: 1200,
  rows: 30,
  written_by: 'spark',
  format_version: '2.6',
  footer_bytes: 200,
  names: ['id'],
  variants: [],
  parts: null,
  row_groups: [
    { rows: 20, bytes: 600, unpacked_bytes: 1200, sorted_by: ['id ascending'] },
    { rows: 10, bytes: 400, unpacked_bytes: 800, sorted_by: [] },
  ],
  columns: [
    column('id'),
    column('name', { type: 'String', physical_type: 'BYTE_ARRAY', bytes: 750, nulls: null }),
    column('empty', { smallest: null, largest: null, nulls: 30, bytes: 0 }),
    column('strange', { smallest: null, largest: null, bytes: 0 }),
  ],
}

const FOLDER: ParquetFolder = {
  kind: 'folder',
  path: 's3://lake/t',
  table: null,
  folders: 1,
  files: 1,
  bytes: 1200,
  hidden: 2,
  entries: [
    { name: 'day=1 a', path: 's3://lake/t/day=1 a', bytes: null, changed_at: null },
    {
      name: 'a.parquet',
      path: 's3://lake/t/a.parquet',
      bytes: 1200,
      changed_at: '2026-12-30T12:00:00Z',
    },
  ],
}

const FILES: FilesBelow = {
  kind: 'files',
  path: 's3://lake/t',
  table: null,
  complete: true,
  bytes: 2400,
  others: 0,
  entries: ['a.parquet', 'day=1 a/b.parquet'].map((name) => ({
    name,
    path: `s3://lake/t/${name}`,
    bytes: 1200,
    changed_at: '2026-12-30T12:00:00Z',
  })),
}

let asked: Record<string, string>[]
let answer: ParquetFile | ParquetFolder | FilesBelow

const server = setupServer(
  http.get('/api/parquet', ({ request }) => {
    asked.push(Object.fromEntries(new URL(request.url).searchParams))
    return HttpResponse.json(answer)
  }),
)

beforeAll(() => server.listen())
beforeEach(() => {
  asked = []
  answer = FILE
})
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function show(address: string) {
  const router = createMemoryRouter(
    [
      { path: '/parquet', element: <ParquetFiles /> },
      { path: '/tables/add', element: <AddTable /> },
    ],
    { initialEntries: [address] },
  )
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

test('a path is opened from the form', async () => {
  const router = show('/parquet')
  expect(screen.getByRole('button', { name: 'Open' })).toBeDisabled()
  expect(asked).toEqual([])
  fireEvent.change(screen.getByRole('textbox'), { target: { value: ' s3://lake/t/a.parquet ' } })
  fireEvent.click(screen.getByRole('button', { name: 'Open' }))
  await screen.findByText('spark')
  expect(asked).toEqual([{ path: 's3://lake/t/a.parquet', deep: 'true' }])
  expect(router.state.location.search).toBe('?path=s3%3A%2F%2Flake%2Ft%2Fa.parquet')
})

test('a file shows its row groups and columns', async () => {
  show('/parquet?path=s3://lake/t/a.parquet')
  expect(await screen.findByText(/30 in 2 row groups/)).toBeInTheDocument()
  expect(screen.getByText('2.0× smaller than unpacked')).toBeInTheDocument()
  expect(screen.getByText('sorted by id ascending')).toBeInTheDocument()

  const name = screen.getByRole('row', { name: /^name/ })
  expect(name).toHaveTextContent('String, stored as BYTE_ARRAY')
  expect(name).toHaveTextContent('Unknown')
  expect(name).toHaveTextContent('75.0%')
  expect(screen.getByRole('row', { name: /^empty/ })).toHaveTextContent('Only nulls')
  expect(screen.getByRole('row', { name: /^strange/ })).toHaveTextContent('Unknown')

  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'STR' } })
  expect(screen.getByText('2 of 4 match')).toBeInTheDocument()
  expect(screen.queryByRole('row', { name: /^id/ })).not.toBeInTheDocument()
})

test('the columns of one row group can be chosen', async () => {
  const router = show('/parquet?path=s3://lake/t/a.parquet&table=7')
  const choice = await screen.findByRole('combobox', { name: 'Row group' })
  fireEvent.change(choice, { target: { value: '1' } })
  await waitFor(() =>
    expect(asked).toContainEqual({
      path: 's3://lake/t/a.parquet',
      table: '7',
      row_group: '1',
      deep: 'true',
    }),
  )
  expect(router.state.location.search).toContain('row_group=1')
  expect(screen.getByRole('link', { name: 'Back to the table' })).toHaveAttribute(
    'href',
    '/tables/7/files',
  )
})

const PLACES = { dictionary: null, bloom_filter: null, column_index: null, offset_index: null }
const PARTS: ParquetFile['parts'] = [
  { kind: 'header', start: 0, bytes: 4, row_group: null },
  { kind: 'row group', start: 4, bytes: 600, row_group: 0 },
  { kind: 'row group', start: 604, bytes: 380, row_group: 1 },
  { kind: 'page indexes', start: 984, bytes: 8, row_group: null },
  { kind: 'footer', start: 992, bytes: 208, row_group: null },
]

/** Nothing has a size in these tests, so each bar is made 1,200 pixels wide. */
function widen(bar: HTMLElement) {
  bar.getBoundingClientRect = () => ({ left: 100, width: 1200 }) as DOMRect
  return bar
}

test('the parts of a file are drawn, and a click on a row group chooses it', async () => {
  answer = { ...FILE, parts: PARTS }
  const router = show('/parquet?path=s3://lake/t/a.parquet')
  const bar = widen(await screen.findByRole('img', { name: /parts of the file/ }))
  const table = screen.getAllByRole('table')[0]
  const rows = within(table).getAllByRole('row').slice(1)
  expect(rows.map((row) => row.textContent)).toEqual([
    'Header4 bytes0.3%0',
    '2 row groups980 bytes81.7%4',
    'Page indexes8 bytes0.7%984',
    'Footer208 bytes17.3%992',
  ])
  fireEvent.mouseMove(bar, { clientX: 900 })
  expect(screen.getByText('Row group 2: 380 bytes, from byte 604')).toBeVisible()
  // The index is small, so it is meant also a little beside it.
  fireEvent.mouseMove(bar, { clientX: 1082 })
  expect(screen.getByText('Page indexes: 8 bytes, from byte 984')).toBeVisible()
  fireEvent.mouseLeave(bar)
  expect(screen.getByText(/Click a row group to see its columns/)).toBeVisible()
  fireEvent.click(bar, { clientX: 1200 })
  expect(router.state.location.search).not.toContain('row_group')

  answer = {
    ...answer,
    columns: [
      column('id', { places: { ...PLACES, start: 604, data: 604 } }),
      column('name', { bytes: 130, places: { ...PLACES, start: 854, data: 900, dictionary: 854 } }),
      column('empty', { bytes: 0, places: { ...PLACES, start: 984, data: 984 } }),
    ],
  }
  fireEvent.click(bar, { clientX: 900 })
  expect(router.state.location.search).toContain('row_group=1')
  const columns = widen(await screen.findByRole('img', { name: /columns of row group 2/ }))
  fireEvent.mouseMove(columns, { clientX: 1200 })
  expect(screen.getByText('name: 130 bytes, from byte 854')).toBeVisible()
})

test('a file whose parts are not known has no drawing', async () => {
  show('/parquet?path=s3://lake/t/a.parquet')
  expect(await screen.findByText('Footer')).toBeVisible()
  expect(screen.queryByRole('region', { name: 'Inside the file' })).toBeNull()
})

test.each([
  [[0, 0], 'Can have nullsNoDefinition levelsNoneEvery row has a value'],
  [
    [1, 0],
    'Can have nullsYesDefinition levelsUp to 1They say which values are there. In its path, 1 part can be null.',
  ],
  [[3, 1], '2 parts can be null, and 1 list or map can be empty.Repetition levelsUp to 1'],
  [[1, 1], 'Can have nullsNo, but a list can be empty'],
])('what the levels %j mean', async ([definition, repetition], expected) => {
  const levels = { definition_level: definition, repetition_level: repetition }
  answer = { ...FILE, columns: [column('id', levels)] }
  show('/parquet?path=s3://lake/t/a.parquet')
  fireEvent.click(await screen.findByRole('button', { name: 'Details of id' }))
  const details = screen.getByText('Definition levels').closest('tr')
  expect(details).toHaveTextContent(expected)
  expect(details).toHaveTextContent('Choose a single row group')
})

test('the details of a column say where its parts start', async () => {
  const places = { ...PLACES, start: 4, dictionary: 4, data: 1234, offset_index: 99 }
  answer = { ...FILE, columns: [column('id', { places })] }
  show('/parquet?path=s3://lake/t/a.parquet')
  const button = await screen.findByRole('button', { name: 'Details of id' })
  fireEvent.click(button)
  const details = screen.getByText('Definition levels').closest('tr')
  expect(details).toHaveTextContent('Dictionary from byte4Data from byte1,234')
  expect(details).toHaveTextContent('Bloom filter from byteNone')
  fireEvent.click(button)
  expect(screen.queryByText('Definition levels')).toBeNull()
})

test('each column says how much smaller compression made it', async () => {
  show('/parquet?path=s3://lake/t/a.parquet')
  expect(await screen.findByRole('row', { name: /^id/ })).toHaveTextContent('2.0× smaller')
  expect(screen.getByRole('row', { name: /^empty/ })).not.toHaveTextContent('smaller')
})

test('a folder leads to what is in it, with the same settings', async () => {
  answer = FOLDER
  show('/parquet?path=s3://lake/t&catalog=lake&view=folder')
  expect(await screen.findByText(/1 folder, 1 file with 1.2 KB, and 2 not shown/)).toBeVisible()
  const rows = within(screen.getByRole('table'))
  expect(rows.getByRole('link', { name: 'day=1 a/' })).toHaveAttribute(
    'href',
    '/parquet?path=s3%3A%2F%2Flake%2Ft%2Fday%3D1+a&catalog=lake&view=folder',
  )
  expect(screen.getByRole('link', { name: 'Open the folder it is in' })).toHaveAttribute(
    'href',
    '/parquet?path=s3%3A%2F%2Flake&catalog=lake&view=folder',
  )
  answer = FILE
  fireEvent.click(rows.getByRole('link', { name: 'a.parquet' }))
  await screen.findByText('spark')
  expect(asked).toContainEqual({ path: 's3://lake/t/a.parquet', catalog: 'lake' })
})

test('all files below a folder are listed, and lead back to the list', async () => {
  answer = FILES
  const router = show('/parquet?path=s3://lake/t&catalog=lake')
  expect(await screen.findByText(/2 Parquet files with 2.4 KB in this folder/)).toBeVisible()
  expect(asked).toEqual([{ path: 's3://lake/t', catalog: 'lake', deep: 'true' }])
  expect(screen.queryByText(/too large/)).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'All files below' })).toHaveAttribute(
    'aria-current',
    'page',
  )

  answer = FILE
  fireEvent.click(screen.getByRole('link', { name: 'day=1 a/b.parquet' }))
  await screen.findByText('spark')
  expect(asked[1]).toEqual({ path: 's3://lake/t/day=1 a/b.parquet', catalog: 'lake', deep: 'true' })
  answer = FILES
  fireEvent.click(screen.getByRole('link', { name: 'Back to the list' }))
  expect(await screen.findByText(/2 Parquet files/)).toBeVisible()
  expect(router.state.location.search).toBe('?path=s3%3A%2F%2Flake%2Ft&catalog=lake')

  answer = FOLDER
  fireEvent.click(screen.getByRole('link', { name: 'Folder by folder' }))
  expect(await screen.findByText(/1 folder, 1 file/)).toBeVisible()
  expect(asked[asked.length - 1]).toEqual({ path: 's3://lake/t', catalog: 'lake' })
})

test('a list that is not complete says so', async () => {
  answer = { ...FILES, complete: false, others: 1, table: 'iceberg' }
  show('/parquet?path=s3://lake/t')
  expect(await screen.findByText(/The first 2 Parquet files with 2.4 KB\./)).toHaveTextContent(
    '1 other file has a name that doesn’t end in .parquet, .parq or .pq.',
  )
  expect(screen.getByText(/too large to show all of it/)).toBeInTheDocument()
  expect(screen.getByText(/looks like the folder of an Iceberg table/)).toBeInTheDocument()
})

test('the folder of a table is not taken for a plain one', async () => {
  answer = { ...FOLDER, table: 'delta', files: 1500 }
  show('/parquet?path=s3://lake/t')
  expect(await screen.findByText(/looks like the folder of a Delta table/)).toBeInTheDocument()
  expect(screen.getByText(/Only the first 2 are shown/)).toBeInTheDocument()
})

test('the reason is shown when nothing can be opened', async () => {
  server.use(
    http.get('/api/parquet', () =>
      HttpResponse.json({ detail: 'This is not a whole Parquet file' }, { status: 502 }),
    ),
  )
  show('/parquet?path=/tables/x.csv')
  expect(await screen.findByRole('alert')).toHaveTextContent('This is not a whole Parquet file.')
})

test('Hive tables of Glue open as folders', async () => {
  const hive: HiveTable[] = [
    { name: 'reviews', location: 's3://lake/reviews/', partitioned_by: ['year', 'month'] },
  ]
  server.use(
    http.get('/api/catalogs', () => HttpResponse.json([{ name: 'lake', kind: 'glue' }])),
    http.get('/api/catalogs/lake/namespaces', () => HttpResponse.json([['old']])),
    http.get('/api/catalogs/lake/tables', () => HttpResponse.json([])),
    http.get('/api/tables', () => HttpResponse.json([])),
    http.get('/api/catalogs/lake/hive-tables', ({ request }) =>
      HttpResponse.json(new URL(request.url).searchParams.get('namespace') === 'old' ? hive : []),
    ),
  )
  show('/tables/add?catalog=lake&namespace=old')
  expect(await screen.findByRole('link', { name: 'reviews by year, month' })).toHaveAttribute(
    'href',
    '/parquet?path=s3%3A%2F%2Flake%2Freviews%2F&catalog=lake',
  )
})
