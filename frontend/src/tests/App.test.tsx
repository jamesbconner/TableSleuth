import { render, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test } from 'vitest'
import App from '@/App'

const server = setupServer()

beforeAll(() => server.listen())
beforeEach(() => window.history.replaceState(null, '', '/status'))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function row(name: string) {
  return within(screen.getByText(name).parentElement!)
}

// One test, because App keeps a single query client: the page must recover by itself.
test(
  'opens the status page, reports a failing API, then recovers',
  { timeout: 20_000 },
  async () => {
    server.use(
      http.get('/api/session', () => new HttpResponse(null, { status: 502 })),
      http.get('/api/status', () => new HttpResponse(null, { status: 502 })),
    )
    render(<App />)

    expect(await screen.findByRole('heading', { name: 'Status' })).toBeInTheDocument()
    expect(await screen.findByText('Not reachable')).toBeInTheDocument()
    expect(screen.getByText(/The API did not answer \(502/)).toBeInTheDocument()
    expect(screen.queryByText('Database')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Download' })).not.toBeInTheDocument()

    server.use(
      http.get('/api/aws', () => HttpResponse.json({ state: 'not_set_up', error: null })),
      http.get('/api/catalogs', () => HttpResponse.json([])),
      http.get('/api/status', () =>
        HttpResponse.json({
          ok: false,
          version: '1.0.0',
          services: [
            { name: 'database', ok: true, error: null },
            { name: 'redis', ok: true, error: null },
            { name: 'worker', ok: false, error: 'No worker answered' },
          ],
        }),
      ),
    )
    expect(await screen.findByText('Database', {}, { timeout: 15_000 })).toBeInTheDocument()
    expect(row('API').getByText('Connected')).toBeInTheDocument()
    expect(row('Database').getByText('Connected')).toBeInTheDocument()
    expect(row('Background worker').getByText('No worker answered')).toBeInTheDocument()
    expect(screen.getByText(/Version 1\.0\.0/)).toBeInTheDocument()
    const download = screen.getByRole('link', { name: 'Download' })
    expect(download).toHaveAttribute('href', '/api/backup')
    expect(screen.queryByText(/did not answer/)).not.toBeInTheDocument()
  },
)
