import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, beforeEach, expect, test, vi } from 'vitest'
import { isPrivate } from '@/utils/connection'

const PASSWORD = 'a password that is long'
let signedIn = false
let asked: string[] = []

const refused = () => HttpResponse.json({ detail: 'Sign in first' }, { status: 401 })
const server = setupServer(
  http.get('/api/session', () => HttpResponse.json({ signed_in: signedIn })),
  http.post('/api/session', async ({ request }) => {
    const { password } = (await request.json()) as { password: string }
    if (password !== PASSWORD) {
      return HttpResponse.json({ detail: 'This is not the password' }, { status: 401 })
    }
    signedIn = true
    return new HttpResponse(null, { status: 204 })
  }),
  http.delete('/api/session', () => {
    signedIn = false
    return new HttpResponse(null, { status: 204 })
  }),
  http.get('/api/tables', () => {
    asked.push('tables')
    return signedIn ? HttpResponse.json([]) : refused()
  }),
  http.get('/api/*', () => (signedIn ? HttpResponse.json([]) : refused())),
)

class FakeSocket {
  close() {}
}

beforeAll(() => server.listen())
beforeEach(() => {
  signedIn = false
  asked = []
  vi.stubGlobal('WebSocket', FakeSocket)
  window.history.replaceState(null, '', '/tables')
})
afterEach(() => {
  server.resetHandlers()
  vi.unstubAllGlobals()
})
afterAll(() => server.close())

/** Opens the application as a new tab does, with nothing loaded before. */
async function open() {
  vi.resetModules()
  const { default: App } = await import('@/App')
  render(<App />)
}

function signInWith(password: string) {
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
}

test('nothing is shown or loaded before the right password', { timeout: 20_000 }, async () => {
  await open()
  expect(await screen.findByLabelText('Password')).toHaveFocus()
  expect(screen.queryByRole('navigation')).not.toBeInTheDocument()

  signInWith('a wrong one')
  expect(await screen.findByText('This is not the password.')).toBeInTheDocument()
  expect(asked).toEqual([])

  signInWith(PASSWORD)
  // The page that was asked for, not the first one.
  expect(
    await screen.findByRole('heading', { name: 'Tables' }, { timeout: 10_000 }),
  ).toBeInTheDocument()
  expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
})

test('signing out hides everything again', { timeout: 20_000 }, async () => {
  signedIn = true
  await open()
  fireEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
  expect(await screen.findByLabelText('Password')).toHaveValue('')
  expect(screen.queryByRole('navigation')).not.toBeInTheDocument()
  expect(document.title).toBe('Sign in · TableSleuth')
})

test('says so when signing out did not work', { timeout: 20_000 }, async () => {
  signedIn = true
  server.use(http.delete('/api/session', () => new HttpResponse(null, { status: 502 })))
  await open()
  fireEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
  expect(await screen.findByRole('button', { name: /Not signed out/ })).toBeInTheDocument()
})

test('asks again when the session has ended', { timeout: 20_000 }, async () => {
  signedIn = true
  server.use(http.get('/api/tables', refused))
  await open()
  await waitFor(() => expect(screen.getByLabelText('Password')).toBeInTheDocument(), {
    timeout: 10_000,
  })
})

test('shows no password field over HTTP on a network', async () => {
  vi.stubGlobal('location', new URL('http://tables.example.com/tables'))
  const { SignedIn } = await import('@/components/SignedIn')
  render(<SignedIn>secret</SignedIn>)
  expect(screen.getByText(/not encrypted/)).toBeInTheDocument()
  expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
  expect(screen.queryByText('secret')).not.toBeInTheDocument()
})

test.each([
  ['http://localhost:3101', true],
  ['http://127.0.0.1:3101', true],
  ['http://[::1]:3101', true],
  ['https://tables.example.com', true],
  ['http://tables.example.com', false],
  ['http://localhost.example.com', false],
  ['http://192.168.1.10:3101', false],
])('%s is private: %s', (address, expected) => {
  expect(isPrivate(new URL(address))).toBe(expected)
})
