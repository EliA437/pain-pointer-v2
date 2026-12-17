import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export const API_URL = import.meta.env.VITE_API_URL as string

// credentials: 'include' sends the HttpOnly session cookie set by the API.
export const api = createClient<paths>({ baseUrl: API_URL, credentials: 'include' })

export type Schemas = components['schemas']

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

interface Result<T> {
  data?: T
  error?: unknown
  response: Response
}

function detail(error: unknown): string {
  const d = (error as { detail?: unknown } | undefined)?.detail
  if (typeof d === 'string') return d
  return 'Something went wrong'
}

/** Returns the data, or throws an ApiError carrying the HTTP status. */
export function unwrap<T>(result: Result<T>): T {
  if (result.data === undefined) throw new ApiError(result.response.status, detail(result.error))
  return result.data
}

/** Like unwrap, but a 404 means "nothing yet" and yields null. */
export function unwrapOrNull<T>(result: Result<T>): T | null {
  if (result.response.status === 404) return null
  return unwrap(result)
}
