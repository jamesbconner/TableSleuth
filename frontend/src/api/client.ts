const BASE = '/api'

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function request<T>(method: string, path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { method })
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`.trim())
  return res.json() as Promise<T>
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
}
