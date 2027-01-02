import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import type {
  Dashboard,
  CatalogTable,
  LibraryTable,
  MaintenanceStatus,
  TablePreview,
  TablesBelow,
  TableSource,
} from '@/api/types'
import AddTable from '@/pages/AddTable'
import TableDetail from '@/pages/TableDetail'
import Tables from '@/pages/Tables'

type Changes = Omit<Partial<LibraryTable>, 'report'> & { report?: Partial<LibraryTable['report']> }

function table({ report, ...changes }: Changes = {}): LibraryTable {
  return {
    id: 1,
    name: 'sales.orders',
    source: { kind: 'catalog', catalog: 'lake', namespace: ['sales'], table: 'orders' },
    report: {
      result: 'readable',
      format: 'iceberg',
      problems: [],
      format_version: '2',
      features: ['Row-level deletes'],
      last_writer: 'spark 4.1.4',
      table_id: 'one',
      location: 's3://lake/orders',
      files: 2520,
      bytes: 15_910_233_924,
      rows: null,
      ...report,
    },
    reported_at: '2026-12-30T12:00:00Z',
    check_error: null,
    recreated_at: null,
    created_at: '2026-12-30T12:00:00Z',
    ...changes,
  }
}

function source(name: string): TableSource {
  return { kind: 'catalog', catalog: 'lake', namespace: ['sales'], table: name }
}

let library: LibraryTable[]
let dashboard: Partial<Dashboard>
const server = setupServer(
  http.get('/api/tasks', () => HttpResponse.json([])),
  http.get('/api/tables/1/inspections', () => HttpResponse.json([])),
  http.get('/api/tables/1/snapshots', () =>
    HttpResponse.json({ total: 0, unread: 0, snapshots: [] }),
  ),
  http.get('/api/catalogs', () => HttpResponse.json([])),
  http.get('/api/dashboard', () => HttpResponse.json(dashboard)),
  http.get('/api/tables', () => HttpResponse.json(library)),
  http.get('/api/tables/1', () =>
    library.length > 0
      ? HttpResponse.json(library[0])
      : HttpResponse.json({ detail: 'There is no such table' }, { status: 404 }),
  ),
  http.post('/api/tables', async ({ request }) => {
    const source = (await request.json()) as TableSource
    if (source.kind === 'path' && source.path === 's3://none') {
      return HttpResponse.json({ detail: 'There is no table at this path' }, { status: 404 })
    }
    library = [table({ source })]
    return HttpResponse.json(library[0], { status: 201 })
  }),
  http.patch('/api/tables/1', async ({ request }) => {
    library = [{ ...library[0], ...((await request.json()) as { name: string }) }]
    return HttpResponse.json(library[0])
  }),
  http.delete('/api/tables/1', () => {
    library = []
    return new HttpResponse(null, { status: 204 })
  }),
)

beforeAll(() => server.listen())
beforeEach(() => {
  vi.stubGlobal(
    'WebSocket',
    class {
      close() {}
    },
  )
  library = [table()]
  dashboard = { by_table: [], not_checked: [] }
  window.localStorage.clear()
})
afterEach(() => {
  vi.unstubAllGlobals()
  server.resetHandlers()
})
afterAll(() => server.close())

function show(address: string) {
  const router = createMemoryRouter(
    [
      { path: '/tables', element: <Tables /> },
      { path: '/tables/add', element: <AddTable /> },
      { path: '/tables/:id/:section?', element: <TableDetail /> },
    ],
    { initialEntries: [address] },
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

test('the list shows what is known, and the filter goes in the address', async () => {
  server.use(http.get('/api/catalogs', () => HttpResponse.json([{ name: 'lake', kind: 'glue' }])))
  library = [
    table(),
    table({
      id: 2,
      name: 'reviews',
      source: { kind: 'path', path: 's3://lake/reviews' },
      report: { format: 'delta', result: 'limited', rows: 2_979_075 },
    }),
    table({ id: 3, name: 'broken', check_error: 'Not reachable' }),
  ]
  const router = show('/tables')
  const orders = within((await screen.findByRole('link', { name: 'sales.orders' })).closest('tr')!)
  expect(orders.getByText('15.9 GB')).toBeInTheDocument()
  expect(orders.getByText('Unknown')).toBeInTheDocument()
  expect(orders.getByText('Readable')).toBeInTheDocument()
  expect(screen.getByText('With limits')).toBeInTheDocument()
  expect(screen.getByText('Can’t be opened')).toBeInTheDocument()

  const filter = screen.getByRole('searchbox', { name: 'Filter tables' })
  fireEvent.change(filter, { target: { value: 'DELTA' } })
  expect(router.state.location.search).toBe('?q=DELTA')
  expect(screen.getByRole('link', { name: 'reviews' })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'sales.orders' })).not.toBeInTheDocument()
  fireEvent.change(filter, { target: { value: 'nothing' } })
  expect(screen.getByText('No table matches this filter.')).toBeInTheDocument()
})

/** The names in the list, in their order. */
function names() {
  return screen.getAllByRole('rowheader').map((each) => each.textContent)
}

test('the list is sorted by a column, and remembers it', async () => {
  library = [
    table({ id: 1, name: 'b10', report: { bytes: 5 } }),
    table({ id: 2, name: 'B9', report: { bytes: null } }),
    table({ id: 3, name: 'a', report: { bytes: 70 } }),
    table({ id: 4, name: 'c', report: { bytes: 5 } }),
  ]
  const router = show('/tables?q=lake')
  await screen.findByRole('link', { name: 'a' })
  expect(names()).toEqual(['a', 'B9', 'b10', 'c'])
  expect(screen.getByRole('columnheader', { name: 'Name' })).toHaveAttribute(
    'aria-sort',
    'ascending',
  )

  const size = screen.getByRole('button', { name: 'Size' })
  fireEvent.click(size)
  expect(names()).toEqual(['a', 'b10', 'c', 'B9'])
  expect(router.state.location.search).toBe('?q=lake&sort=bytes&descending=true')
  fireEvent.click(size)
  // What is not known stays at the end.
  expect(names()).toEqual(['b10', 'c', 'a', 'B9'])
  expect(router.state.location.search).toBe('?q=lake&sort=bytes')

  cleanup()
  show('/tables')
  await screen.findByRole('link', { name: 'a' })
  expect(names()).toEqual(['b10', 'c', 'a', 'B9'])
  cleanup()
  // The address counts more.
  show('/tables?sort=name&descending=true')
  await screen.findByRole('link', { name: 'a' })
  expect(names()).toEqual(['c', 'b10', 'B9', 'a'])
})

test('the list shows open findings, and the worst can come first', async () => {
  const all = ['clean', 'many low', 'one high', 'gone', 'new']
  library = all.map((name, index) => table({ id: index + 1, name }))
  dashboard = {
    by_table: [
      { table_id: 2, table_name: all[2 - 1], low: 60, medium: 0, high: 0 },
      { table_id: 3, table_name: all[3 - 1], low: 0, medium: 1, high: 1 },
      { table_id: 4, table_name: all[4 - 1], low: 0, medium: 2, high: 0 },
    ],
    // One that can no longer be opened still has the findings from before.
    not_checked: [
      { table_id: 4, table_name: 'gone', reason: 'Access denied' },
      { table_id: 5, table_name: 'new', reason: 'No inspection' },
    ],
  }
  show('/tables?sort=findings&descending=true')
  const link = await screen.findByRole('link', { name: '1 high, 1 medium' })
  expect(link).toHaveAttribute('href', '/tables/3/findings')
  expect(names()).toEqual(['one high', 'gone', 'many low', 'clean', 'new'])
  const row = (name: string) => within(screen.getByRole('row', { name: new RegExp(`^${name}`) }))
  expect(row('clean').getByText('None')).toBeInTheDocument()
  expect(row('new').getByText('Not checked')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Open findings' }))
  expect(names()).toEqual(['clean', 'many low', 'gone', 'one high', 'new'])
})

test('unknown findings are not shown as none', async () => {
  server.use(http.get('/api/dashboard', () => new HttpResponse(null, { status: 500 })))
  library = [table({ report: { rows: 1 } })]
  show('/tables')
  expect(await screen.findByText('Unknown')).toBeInTheDocument()
})

test('the list shows each catalog with its kind', async () => {
  server.use(
    http.get('/api/catalogs', () => HttpResponse.json([{ name: 'lake', kind: 's3tables' }])),
  )
  library = [table(), table({ id: 2, name: 'x', source: { kind: 'path', path: '/data/x' } })]
  show('/tables')
  expect(await screen.findByText('S3 Tables')).toBeInTheDocument()
  expect(screen.getByRole('columnheader', { name: 'Catalog' })).toBeInTheDocument()
  expect(screen.getByText('Local path')).toBeInTheDocument()
  expect(screen.queryByText(/No longer configured/)).not.toBeInTheDocument()
  expect(screen.queryByText(/no longer has/)).not.toBeInTheDocument()
})

test('a catalog that was renamed is noticed', async () => {
  server.use(http.get('/api/catalogs', () => HttpResponse.json([{ name: 'new', kind: 'glue' }])))
  const inNew: TableSource = { kind: 'catalog', catalog: 'new', namespace: ['a'], table: 'b' }
  library = [
    table({ check_error: 'There is no catalog named lake in the configuration' }),
    table({ id: 2, name: 'two' }),
    table({ id: 3, name: 'three', source: inNew }),
    table({ id: 4, name: 'four', source: { kind: 'path', path: '/data/x' } }),
  ]
  const router = show('/tables')
  expect(await screen.findByText(/2 tables can’t be read/)).toHaveTextContent(
    'because .pyiceberg.yaml no longer has lake. If the catalog only got another name',
  )
  expect(screen.getAllByText('No longer configured')).toHaveLength(2)
  expect(screen.getAllByText('Can’t be opened')).toHaveLength(2)
  await act(() => router.navigate('/tables/1'))
  expect(await screen.findByText(/1 table can’t be read/)).toBeInTheDocument()
  // Once is enough.
  expect(screen.queryByText(/The table could not be opened/)).not.toBeInTheDocument()
})

test('tables move to the new name of their catalog, unless they are others', async () => {
  const asked: unknown[] = []
  server.use(
    http.get('/api/catalogs', () =>
      HttpResponse.json([
        { name: 'new', kind: 'glue' },
        { name: 'odd', kind: 'unsupported' },
      ]),
    ),
    http.put('/api/tables/:id/catalog', async ({ params, request }) => {
      const { catalog } = (await request.json()) as { catalog: string }
      asked.push([params.id, catalog])
      if (params.id === '2') {
        const detail = 'new has another table under this name'
        return HttpResponse.json({ detail }, { status: 409 })
      }
      const moved = { ...source('orders'), catalog }
      library = library.map((each) => (each.id === 1 ? { ...each, source: moved } : each))
      return HttpResponse.json(library[0])
    }),
  )
  const elsewhere: TableSource = { kind: 'catalog', catalog: 'old', namespace: ['a'], table: 'b' }
  library = [
    table(),
    table({ id: 2, name: 'two' }),
    table({ id: 3, name: 'three', source: elsewhere }),
  ]
  show('/tables')
  const choice = await screen.findByLabelText('New catalog for the tables of lake')
  expect(within(choice).queryByText(/odd/)).not.toBeInTheDocument()
  const move = screen.getByRole('button', { name: 'Move 2 tables' })
  expect(move).toBeDisabled()
  fireEvent.change(choice, { target: { value: 'new' } })
  fireEvent.click(move)

  expect(await screen.findByText(/two was not moved/)).toHaveTextContent(
    'two was not moved: new has another table under this name.',
  )
  expect(asked).toEqual([
    ['1', 'new'],
    ['2', 'new'],
  ])
  // The other catalog is not touched, and the table that moved is no longer listed.
  await waitFor(() =>
    expect(screen.getAllByRole('button', { name: 'Move 1 table' })).toHaveLength(2),
  )
  expect(await screen.findByText('AWS Glue')).toBeInTheDocument()
})

test('a table moves from its own page', async () => {
  server.use(
    http.get('/api/catalogs', () => HttpResponse.json([{ name: 'new', kind: 'glue' }])),
    http.put('/api/tables/1/catalog', () => {
      library = [table({ source: { ...source('orders'), catalog: 'new' } as TableSource })]
      return HttpResponse.json(library[0])
    }),
  )
  show('/tables/1')
  fireEvent.change(await screen.findByLabelText('New catalog for the tables of lake'), {
    target: { value: 'new' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Move 1 table' }))
  expect(await screen.findByText('new / sales / orders')).toBeInTheDocument()
  expect(screen.queryByText(/can’t be read/)).not.toBeInTheDocument()
})

test('nothing is said about catalogs when they can not be listed', async () => {
  server.use(
    http.get('/api/catalogs', () =>
      HttpResponse.json({ detail: 'The catalog file has a mistake' }, { status: 502 }),
    ),
  )
  show('/tables')
  expect(await screen.findByText('lake')).toBeInTheDocument()
  await new Promise((done) => setTimeout(done, 50))
  expect(screen.queryByText(/No longer configured/)).not.toBeInTheDocument()
})

function inIceberg(...names: string[]): CatalogTable[] {
  return names.map((name) => ({ name, format: 'iceberg' }))
}

test('a table is found by going through a catalog, and added once', async () => {
  library = []
  const asked: string[] = []
  server.use(
    http.get('/api/catalogs', () => HttpResponse.json([{ name: 'my lake', kind: 'rest' }])),
    http.get('/api/catalogs/my%20lake/namespaces', ({ request }) => {
      const parent = new URL(request.url).searchParams.getAll('parent')
      return HttpResponse.json(parent.length === 0 ? [['a.b']] : [])
    }),
    http.get('/api/catalogs/my%20lake/tables', ({ request }) => {
      asked.push(...new URL(request.url).searchParams.getAll('namespace'))
      return HttpResponse.json(inIceberg('orders', 'items'))
    }),
  )
  const router = show('/tables/add')
  fireEvent.click(await screen.findByRole('link', { name: 'Catalog: my lake Type: REST' }))
  expect(await screen.findByRole('heading', { name: 'Namespaces' })).toBeVisible()
  fireEvent.click(await screen.findByRole('link', { name: 'a.b' }))
  const tables = within(await screen.findByRole('region', { name: 'Tables' }))
  expect(tables.getByRole('heading', { name: 'Tables' })).toBeVisible()
  // It has no namespaces in it, so there is no heading for them.
  expect(screen.queryByRole('heading', { name: 'Namespaces' })).not.toBeInTheDocument()
  fireEvent.click(tables.getByRole('button', { name: 'Add orders' }))
  expect(await screen.findByRole('link', { name: 'In the library' })).toHaveAttribute(
    'href',
    '/tables/1',
  )
  expect(screen.getByRole('button', { name: 'Add items' })).toBeEnabled()
  expect(asked).toEqual(['a.b'])
  expect(library[0].source).toEqual({
    kind: 'catalog',
    catalog: 'my lake',
    namespace: ['a.b'],
    table: 'orders',
  })
  expect(router.state.location.search).toBe('?catalog=my+lake&namespace=a.b')
})

function haveCatalog(names: string[], tables = inIceberg(...names)) {
  server.use(
    http.get('/api/catalogs', () => HttpResponse.json([{ name: 'lake', kind: 'glue' }])),
    http.get('/api/catalogs/lake/namespaces', () => HttpResponse.json([['sales']])),
    http.get('/api/catalogs/lake/tables', () => HttpResponse.json(tables)),
  )
}

test('all tables of a namespace are added one by one, and failures are named', async () => {
  library = [table({ source: source('one') })]
  let running = 0
  let most = 0
  const asked: string[] = []
  haveCatalog(['one', 'two', 'broken', 'twice', 'five'])
  server.use(
    http.post('/api/tables', async ({ request }) => {
      const added = (await request.json()) as Extract<TableSource, { kind: 'catalog' }>
      asked.push(added.table)
      most = Math.max(most, ++running)
      await new Promise((resolve) => setTimeout(resolve, 20))
      running -= 1
      if (added.table === 'broken') {
        return HttpResponse.json({ detail: 'No permission' }, { status: 502 })
      }
      const created = table({ id: asked.length + 1, source: added })
      library = [...library, created]
      return added.table === 'twice'
        ? HttpResponse.json({ detail: 'In the library already' }, { status: 409 })
        : HttpResponse.json(created, { status: 201 })
    }),
  )
  show('/tables/add?catalog=lake&namespace=sales')
  fireEvent.click(await screen.findByRole('button', { name: 'Add all 4' }))
  expect(await screen.findByText('Checking table 1 of 4…')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Add five' })).toBeDisabled()

  await waitFor(() => expect(screen.queryByText(/Checking table/)).not.toBeInTheDocument())
  expect(asked).toEqual(['two', 'broken', 'twice', 'five'])
  expect(most).toBe(1)
  expect(screen.getAllByRole('link', { name: 'In the library' })).toHaveLength(4)
  expect(screen.getByRole('alert')).toHaveTextContent(/^broken could not be added: No permission.$/)
  expect(screen.getByRole('button', { name: 'Add broken' })).toBeEnabled()
})

test('adding all tables can be stopped', async () => {
  library = []
  let asked = 0
  let answer = () => {}
  haveCatalog(['one', 'two', 'three'])
  server.use(
    http.post('/api/tables', async () => {
      asked += 1
      await new Promise<void>((resolve) => (answer = resolve))
      library = [table({ source: source('one') })]
      return HttpResponse.json(library[0], { status: 201 })
    }),
  )
  show('/tables/add?catalog=lake&namespace=sales')
  fireEvent.click(await screen.findByRole('button', { name: 'Add all 3' }))
  await waitFor(() => expect(asked).toBe(1))
  fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
  answer()
  expect(await screen.findByRole('button', { name: 'Add all 2' })).toBeInTheDocument()
  expect(asked).toBe(1)
})

test('a path that has no table says so, and a good one opens the table', async () => {
  server.use(http.get('/api/catalogs', () => HttpResponse.json([])))
  const router = show('/tables/add')
  const path = screen.getByRole('textbox', { name: 'Path of the table' })
  const add = screen.getByRole('button', { name: 'Add' })
  expect(add).toBeDisabled()
  fireEvent.change(path, { target: { value: 's3://none' } })
  fireEvent.click(add)
  expect(await screen.findByRole('alert')).toHaveTextContent('There is no table at this path.')

  fireEvent.change(path, { target: { value: ' s3://lake/orders ' } })
  fireEvent.click(add)
  await waitFor(() => expect(router.state.location.pathname).toBe('/tables/1'))
  expect(library[0].source).toEqual({ kind: 'path', path: 's3://lake/orders' })
})

function preview(changes: Partial<TablePreview> = {}): TablePreview {
  const column = { id: null, nested: false, required: false, comment: null, default: null }
  return {
    report: table().report,
    changed_at: '2026-12-29T12:00:00Z',
    columns: [
      { ...column, path: 'id', type: 'long' },
      { ...column, path: 'buyer', type: 'struct' },
      { ...column, path: 'buyer.name', type: 'string' },
    ],
    ...changes,
  }
}

test('a table of a catalog is shown before it is added, and the filter stays', async () => {
  library = []
  const asked: unknown[] = []
  haveCatalog(['orders', ...Array.from({ length: 10 }, (_, number) => `other${number}`)])
  server.use(
    http.post('/api/tables/preview', async ({ request }) => {
      asked.push(await request.json())
      return HttpResponse.json(preview())
    }),
  )
  const router = show('/tables/add?catalog=lake&namespace=sales')
  const filter = await screen.findByRole('searchbox', { name: 'Filter this list' })
  fireEvent.change(filter, { target: { value: 'ord' } })
  expect(asked).toEqual([])
  fireEvent.click(screen.getByRole('link', { name: 'orders' }))

  const shown = within(await screen.findByRole('region', { name: 'orders' }))
  expect(await shown.findByText('15.9 GB')).toBeInTheDocument()
  expect(shown.getByText('Readable')).toBeInTheDocument()
  expect(shown.getByText('Last changed').nextSibling).toHaveTextContent(
    new Date('2026-12-29T12:00:00Z').toLocaleString(),
  )
  expect(shown.getByRole('rowheader', { name: 'buyer.name' })).toBeInTheDocument()
  expect(asked).toEqual([source('orders')])
  expect(library).toEqual([])

  fireEvent.click(shown.getByRole('button', { name: 'Add orders' }))
  expect(await shown.findByRole('link', { name: 'In the library' })).toBeInTheDocument()
  await act(() => router.navigate(-1))
  expect(await screen.findByRole('searchbox', { name: 'Filter this list' })).toHaveValue('ord')
  expect(screen.queryByText('other1')).not.toBeInTheDocument()
})

test('Delta tables of a catalog are listed with Iceberg ones, and say so', async () => {
  library = []
  haveCatalog(
    [],
    [
      { name: 'orders', format: 'iceberg' },
      { name: 'visits', format: 'delta' },
    ],
  )
  show('/tables/add?catalog=lake&namespace=sales')
  const list = within(await screen.findByRole('list', { name: 'Tables' }))
  expect(list.getAllByRole('listitem').map((each) => each.textContent)).toEqual([
    'orders IcebergAdd',
    'visits DeltaAdd',
  ])
  fireEvent.click(list.getByRole('button', { name: 'Add visits' }))
  expect(await list.findByRole('link', { name: 'In the library' })).toBeInTheDocument()
  expect(library[0].source).toEqual(source('visits'))
})

test('a table can not be selected while all are being added', async () => {
  library = []
  let answer = () => {}
  haveCatalog(['one', 'two'])
  server.use(
    http.post('/api/tables', async () => {
      await new Promise<void>((resolve) => (answer = resolve))
      return HttpResponse.json(table(), { status: 201 })
    }),
  )
  show('/tables/add?catalog=lake&namespace=sales')
  fireEvent.click(await screen.findByRole('button', { name: 'Add all 2' }))
  await waitFor(() => expect(screen.queryByRole('link', { name: 'one' })).not.toBeInTheDocument())
  fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
  await waitFor(() => {
    answer()
    expect(screen.getByRole('link', { name: 'one' })).toBeInTheDocument()
  })
})

test('a path is shown before it is added, and tried again after an error', async () => {
  library = []
  const unreadable = { ...table().report, result: 'unreadable' as const, problems: ['It is odd'] }
  const answers = [
    HttpResponse.json({ detail: 'No permission' }, { status: 502 }),
    HttpResponse.json(preview({ changed_at: null })),
    HttpResponse.json(preview({ changed_at: null, columns: [], report: unreadable })),
  ]
  server.use(http.post('/api/tables/preview', () => answers.shift()))
  const router = show('/tables/add')
  const path = screen.getByRole('textbox', { name: 'Path of the table' })
  const details = screen.getByRole('button', { name: 'Show details' })
  expect(details).toBeDisabled()
  fireEvent.change(path, { target: { value: ' s3://lake/orders ' } })
  fireEvent.click(details)
  expect(await screen.findByRole('alert')).toHaveTextContent('No permission.')
  fireEvent.click(details)
  expect(await screen.findByText('Nothing was written yet')).toBeInTheDocument()
  expect(screen.getByText('s3://lake/orders')).toBeInTheDocument()

  // What is shown belongs to the path that was asked for.
  fireEvent.change(path, { target: { value: 's3://lake/odd' } })
  expect(screen.queryByText('Nothing was written yet')).not.toBeInTheDocument()
  fireEvent.click(details)
  expect(await screen.findByText('It is odd.')).toBeInTheDocument()
  expect(screen.getByText('Not readable')).toBeInTheDocument()
  expect(screen.queryByText('Last changed')).not.toBeInTheDocument()
  expect(screen.queryByRole('searchbox', { name: 'Filter columns' })).not.toBeInTheDocument()
  expect(library).toEqual([])
  expect(router.state.location.pathname).toBe('/tables/add')
})

test('tables in a folder are found, and those in the library are known', async () => {
  const inGlue = table({ id: 7, source: source('orders') })
  library = [inGlue]
  const asked: (string | null)[] = []
  let answer: () => Response = () =>
    HttpResponse.json({ detail: 'There is no folder at this path' }, { status: 404 })
  server.use(
    http.get('/api/tables/below', ({ request }) => {
      asked.push(new URL(request.url).searchParams.get('path'))
      return answer()
    }),
    http.post('/api/tables/preview', () => HttpResponse.json(preview())),
  )
  const router = show('/tables/add')
  const find = screen.getByRole('button', { name: 'Find tables' })
  expect(find).toBeDisabled()
  fireEvent.change(screen.getByRole('textbox', { name: 'Path of the table' }), {
    target: { value: ' D:/lake ' },
  })
  fireEvent.click(find)
  expect(await screen.findByRole('alert')).toHaveTextContent('There is no folder at this path.')

  // The same folder again, which is there now.
  const below: TablesBelow = {
    path: 'D:/lake',
    complete: false,
    tables: [
      { name: 'orders', path: 'D:/lake/orders', format: 'delta', library_id: 7 },
      { name: 'old/items', path: 'D:/lake/old/items', format: 'iceberg', library_id: null },
      { name: 'visits', path: 'D:/lake/visits', format: 'delta', library_id: null },
    ],
  }
  answer = () => HttpResponse.json(below)
  fireEvent.click(find)
  const list = within(await screen.findByRole('list', { name: 'Tables found' }))
  expect(await list.findByRole('link', { name: 'In the library' })).toBeInTheDocument()
  expect(list.getAllByRole('listitem').map((each) => each.textContent)).toEqual([
    'orders DeltaIn the library',
    'old/items IcebergAdd',
    'visits DeltaAdd',
  ])
  expect(
    screen.getByText('The first 3 tables in D:/lake and the folders in it.'),
  ).toBeInTheDocument()
  expect(screen.getByText(/too large to look at all of it/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Add all 2' })).toBeInTheDocument()
  expect(asked).toEqual(['D:/lake', 'D:/lake'])

  fireEvent.click(list.getByRole('link', { name: 'old/items' }))
  const shown = within(await screen.findByRole('region', { name: 'old/items' }))
  expect(await shown.findByText('Readable')).toBeInTheDocument()
  fireEvent.click(shown.getByRole('button', { name: 'Add old/items' }))
  expect(await shown.findByRole('link', { name: 'In the library' })).toBeInTheDocument()
  expect(library[library.length - 1].source).toEqual({ kind: 'path', path: 'D:/lake/old/items' })

  fireEvent.click(screen.getByRole('link', { name: 'All tables found in D:/lake' }))
  expect(await screen.findByRole('button', { name: 'Add visits' })).toBeEnabled()
  expect(screen.queryByRole('button', { name: 'Add old/items' })).not.toBeInTheDocument()
  expect(router.state.location.search).toBe('?under=D%3A%2Flake')
  expect(asked).toHaveLength(2)
})

test('a folder without tables says so', async () => {
  library = []
  const answer: TablesBelow = { path: 's3://lake', complete: true, tables: [] }
  server.use(http.get('/api/tables/below', () => HttpResponse.json(answer)))
  show('/tables/add?under=s3%3A%2F%2Flake')
  expect(
    await screen.findByText('No tables in s3://lake and the folders in it.'),
  ).toBeInTheDocument()
  expect(screen.getByRole('textbox', { name: 'Path of the table' })).toHaveValue('s3://lake')
})

test('a table in S3 Tables shows how its maintenance is going', async () => {
  const status: MaintenanceStatus = {
    jobs: [
      {
        kind: 'compaction',
        state: 'successful',
        last_run: '2026-12-29T23:55:40Z',
        failure: null,
        settings: { targetFileSizeMB: 512, newSetting: 'x' },
      },
      {
        kind: 'snapshots',
        state: 'failed',
        last_run: '2026-12-29T23:55:40Z',
        failure: 'Tags are not supported',
        settings: {},
      },
      { kind: 'files', state: 'not_yet_run', last_run: null, failure: null, settings: {} },
    ],
    storage_class: null,
    replicas: [],
    problems: ['The storage class could not be read: No permission'],
  }
  server.use(
    http.get('/api/catalogs', () => HttpResponse.json([{ name: 'lake', kind: 's3tables' }])),
    http.get('/api/tables/1/maintenance', () => HttpResponse.json(status)),
  )
  show('/tables/1')
  const section = within(await screen.findByRole('region', { name: 'Maintenance by AWS' }))
  expect(await section.findByText('Successful')).toBeInTheDocument()
  expect(section.getByText('Target file size: 512 MB · newSetting: x')).toBeInTheDocument()
  expect(section.getByText('Failed')).toBeInTheDocument()
  expect(section.getByText('AWS says: Tags are not supported')).toBeInTheDocument()
  expect(section.getByText('Not run yet')).toBeInTheDocument()
  expect(section.getByText('Unknown')).toBeInTheDocument()
  expect(section.getByText('None')).toBeInTheDocument()
  expect(section.getByText(/could not be read: No permission/)).toBeInTheDocument()
  expect(section.getByText(/^Not available/)).toBeInTheDocument()
})

test('tables in other catalogs have no maintenance section', async () => {
  let asked = false
  server.use(
    http.get('/api/catalogs', () => {
      asked = true
      return HttpResponse.json([{ name: 'lake', kind: 'glue' }])
    }),
  )
  show('/tables/1')
  await waitFor(() => expect(asked).toBe(true))
  expect(await screen.findByText('2,520')).toBeInTheDocument()
  expect(screen.queryByText('Maintenance by AWS')).not.toBeInTheDocument()
})

test('an unreadable table says why, without empty numbers', async () => {
  library = [
    table({
      report: {
        result: 'unreadable',
        problems: ['It has a column of type variant'],
        format_version: null,
        files: null,
        bytes: null,
      },
    }),
  ]
  show('/tables/1')
  expect(await screen.findByText('Not readable')).toBeInTheDocument()
  expect(screen.getByText('It has a column of type variant.')).toBeInTheDocument()
  expect(screen.queryByText('Rows')).not.toBeInTheDocument()
  expect(screen.queryByText('Features in use')).not.toBeInTheDocument()
})

test('a table that can no longer be opened keeps the earlier report and says so', async () => {
  library = [table({ check_error: 'Not reachable' })]
  show('/tables/1')
  expect(await screen.findByText('Can’t be opened')).toBeInTheDocument()
  expect(screen.getByText(/could not be opened: Not reachable/)).toBeInTheDocument()
  expect(screen.getByText('2,520')).toBeInTheDocument()
})

test('a table can be renamed, and removed after a question', async () => {
  const router = show('/tables/1')
  fireEvent.click(await screen.findByRole('button', { name: 'Rename' }))
  fireEvent.change(screen.getByRole('textbox', { name: 'Name in the library' }), {
    target: { value: 'Orders' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Save name' }))
  expect(await screen.findByRole('heading', { name: 'Orders' })).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
  expect(library).toHaveLength(1)
  const question = within(screen.getByText(/The table itself stays/).parentElement!)
  fireEvent.click(question.getByRole('button', { name: 'Remove' }))
  await waitFor(() => expect(router.state.location.pathname).toBe('/tables'))
  expect(await screen.findByText(/No tables yet/)).toBeInTheDocument()
})
