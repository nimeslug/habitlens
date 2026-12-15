import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.tsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

// Gerçek API yerine sahte bir fetch: testler sunucuya ihtiyaç duymaz.
function mockFetch(response: Response | Error) {
  const fetch = vi.fn(() =>
    response instanceof Error ? Promise.reject(response) : Promise.resolve(response),
  )
  vi.stubGlobal('fetch', fetch)
  return fetch
}

test('lists the loaded months', async () => {
  const fetch = mockFetch(
    Response.json([
      { year: 2026, month: 2, tracked_days: 28, untracked_days: 0, pending_days: 0 },
      { year: 2026, month: 11, tracked_days: 21, untracked_days: 9, pending_days: 0 },
    ]),
  )

  render(<App />)

  expect(await screen.findByText('Şubat 2026')).toBeDefined()
  expect(screen.getByText('Kasım 2026')).toBeDefined()
  expect(fetch).toHaveBeenCalledWith('/api/months')
})

test('says when there are no months yet', async () => {
  mockFetch(Response.json([]))

  render(<App />)

  expect(await screen.findByText('Henüz yüklenmiş ay yok.')).toBeDefined()
})

test('shows an error when the API is down', async () => {
  mockFetch(new Response(null, { status: 502 }))

  render(<App />)

  expect((await screen.findByRole('alert')).textContent).toContain('502')
})
