import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { MemoryRouter } from 'react-router'
import { afterAll, afterEach, beforeAll, expect, test } from 'vitest'
import type { Limit } from '@/api/types'
import Settings from '@/pages/Settings'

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

const server = setupServer(http.get('/api/limits', () => HttpResponse.json(LIMITS)))

beforeAll(() => server.listen())
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function show() {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <Settings />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

test('limits are shown in units that people use, and saved in those of the API', async () => {
  let sent: unknown
  server.use(
    http.put('/api/limits', async ({ request }) => {
      sent = await request.json()
      return HttpResponse.json(LIMITS)
    }),
  )
  show()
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
  show()
  const medium = await screen.findByRole('spinbutton', { name: 'Medium' })
  fireEvent.change(medium, { target: { value: '50' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save the limits' }))
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('too low'))
  expect(medium).toHaveValue(50)
})

test('the backup can be downloaded, also when the limits can not be loaded', async () => {
  server.use(http.get('/api/limits', () => new HttpResponse(null, { status: 500 })))
  show()
  expect(await screen.findByRole('alert')).toHaveTextContent('The limits could not be loaded')
  expect(screen.getByRole('link', { name: 'Download' })).toHaveAttribute('href', '/api/backup')
  const target = screen.getByRole('link', { name: 'Go to the backup' }).getAttribute('href')
  expect(screen.getByRole('heading', { name: 'Backup' }).id).toBe(target?.slice(1))
})
