import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, expect, test, vi } from 'vitest'
import type { Trend, TrendPoint } from '@/api/types'
import { Trends } from '@/components/Trends'

let trend: Trend
const server = setupServer(http.get('/api/tables/1/trend', () => HttpResponse.json(trend)))

beforeAll(() => server.listen())
afterEach(() => {
  server.resetHandlers()
  vi.restoreAllMocks()
})
afterAll(() => server.close())

const NO_TOTALS = {
  bytes: null,
  rows: null,
  stored_rows: null,
  data_files: null,
  delete_files: null,
}

function point(day: number, totals: Partial<TrendPoint> = {}): TrendPoint {
  return {
    snapshot_id: String(day),
    committed_at: `2026-12-${String(day).padStart(2, '0')}T12:00:00Z`,
    bytes: day * 1_000_000,
    rows: day * 100,
    stored_rows: day * 100,
    data_files: day,
    delete_files: 0,
    ...totals,
  }
}

function show(points: TrendPoint[], total = points.length) {
  trend = { total, points }
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <Trends id={1} names="versions" />
    </QueryClientProvider>,
  )
}

const charts = () => screen.getAllByRole('img').map((each) => each.getAttribute('aria-label'))

test('shows how each total changed, and leaves out deletes that never were', async () => {
  show([point(1), point(5), point(3)])
  expect(await screen.findByText('Over time')).toBeInTheDocument()
  expect(charts()).toEqual([
    'Size: from 1 MB to 3 MB, at most 5 MB',
    'Rows: from 100 to 300, at most 500',
    'Data files: from 1 to 3, at most 5',
  ])
  expect(screen.getByText(/^Now, written/)).toBeInTheDocument()
  expect(screen.queryByText(/Gaps are|These are the newest/)).not.toBeInTheDocument()
})

test('never mixes rows before and after deletes in one line', async () => {
  show([point(1), point(2, { rows: null, stored_rows: 200, delete_files: 1 })])
  await screen.findByText('Over time')
  expect(charts().slice(1)).toEqual([
    'Rows before deletes: from 100 to 200, at most 200',
    'Data files: from 1 to 2, at most 2',
    'Delete files: from 0 to 1, at most 1',
  ])
})

test('pointing at one chart shows that version in all of them', async () => {
  show([point(1), point(11), point(21)])
  await screen.findByText('Over time')
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({
    left: 0,
    width: 100,
  } as DOMRect)
  const area = screen.getAllByRole('img')[0].querySelector('.cursor-crosshair')!
  fireEvent.pointerMove(area, { clientX: 45 })
  expect(screen.getByText(/^Version 11, written/)).toBeInTheDocument()
  expect(screen.getByText('11 MB')).toBeInTheDocument()
  expect(screen.getByText('1,100')).toBeInTheDocument()
  fireEvent.pointerLeave(area)
  expect(screen.getByText(/^Now, written/)).toBeInTheDocument()
})

test('says that totals are missing, also those of the newest version', async () => {
  show([point(1, NO_TOTALS), point(2), point(3), point(4, NO_TOTALS)], 5000)
  await screen.findByText('Over time')
  expect(screen.getAllByText('Unknown')).toHaveLength(3)
  expect(screen.getByText(/Gaps are versions without totals/)).toBeInTheDocument()
  expect(screen.getByText(/the newest 4 of 5,000/)).toBeInTheDocument()
})

test('needs two versions with totals', async () => {
  const { container } = show([point(1), point(2, NO_TOTALS)])
  await vi.waitFor(() => expect(server.listHandlers()).toHaveLength(1))
  await new Promise((resolve) => setTimeout(resolve, 100))
  expect(container).toBeEmptyDOMElement()
})

test('says that the charts could not be loaded', async () => {
  server.use(
    http.get('/api/tables/1/trend', () => HttpResponse.json({ detail: 'Broken' }, { status: 500 })),
  )
  show([])
  expect(await screen.findByRole('alert')).toHaveTextContent('The charts could not be loaded')
})
