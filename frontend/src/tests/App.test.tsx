import { render, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test } from 'vitest'
import App from '@/App'

const server = setupServer()

beforeAll(() => server.listen())
beforeEach(() => window.history.replaceState(null, '', '/'))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

// One test, because App keeps a single query client: the page must recover by itself.
test(
  'opens the status page, reports a failing API, then recovers',
  { timeout: 20_000 },
  async () => {
    server.use(http.get('/api/health', () => new HttpResponse(null, { status: 502 })))
    render(<App />)

    expect(await screen.findByRole('heading', { name: 'Status' })).toBeInTheDocument()
    expect(window.location.pathname).toBe('/status')
    expect(await screen.findByText('Not reachable')).toBeInTheDocument()
    expect(screen.getByText(/The API did not answer \(502/)).toBeInTheDocument()

    server.use(http.get('/api/health', () => HttpResponse.json({ status: 'ok' })))
    expect(await screen.findByText('Connected', {}, { timeout: 15_000 })).toBeInTheDocument()
    expect(screen.queryByText(/did not answer/)).not.toBeInTheDocument()
  },
)
