import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.tsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

// Sahte API: adrese göre hazır cevap döndürür. Listede olmayan adres 404 alır.
function mockApi(routes: Record<string, unknown>) {
  const fetch = vi.fn((url: string) =>
    Promise.resolve(
      url in routes ? Response.json(routes[url]) : new Response(null, { status: 404 }),
    ),
  )
  vi.stubGlobal('fetch', fetch)
  return fetch
}

const MONTHS = [
  { year: 2026, month: 2, tracked_days: 28, untracked_days: 0, pending_days: 0 },
  { year: 2026, month: 11, tracked_days: 21, untracked_days: 9, pending_days: 0 },
]

test('lists the loaded months', async () => {
  const fetch = mockApi({ '/api/months': MONTHS })

  render(<App />)

  expect(await screen.findByText('Şubat 2026')).toBeDefined()
  expect(screen.getByText('Kasım 2026')).toBeDefined()
  expect(fetch).toHaveBeenCalledWith('/api/months')
})

test('says when there are no months yet', async () => {
  mockApi({ '/api/months': [] })

  render(<App />)

  expect(await screen.findByText('Henüz yüklenmiş ay yok.')).toBeDefined()
})

test('shows an error when the API is down', async () => {
  vi.stubGlobal('fetch', () => Promise.resolve(new Response(null, { status: 502 })))

  render(<App />)

  expect((await screen.findByRole('alert')).textContent).toContain('502')
})

test('opens a month and shows completion rates', async () => {
  mockApi({
    '/api/months': MONTHS,
    '/api/months/2026/2/completion': [
      {
        definition: 'coffee',
        name: 'Coffee',
        done: 28,
        uncertain: 0,
        tracked_days: 28,
        rate_min: 1,
        rate_max: 1,
      },
      {
        definition: 'exercise',
        name: 'Exercise',
        done: 14,
        uncertain: 2,
        tracked_days: 28,
        rate_min: 0.5,
        rate_max: 0.571,
      },
    ],
  })
  render(<App />)

  fireEvent.click(await screen.findByText('Şubat 2026'))

  expect(await screen.findByRole('heading', { name: 'Şubat 2026' })).toBeDefined()
  expect(screen.getByText('Coffee')).toBeDefined() // kod değil, okunaklı ad
  expect(screen.queryByText('coffee')).toBeNull() // kod gösterilmiyor
  expect(screen.getByText('28/28')).toBeDefined()
  expect(screen.getByText('100%')).toBeDefined()
  expect(screen.getByText('50%–57%')).toBeDefined() // emin olunmayan 2 gün: aralık

  fireEvent.click(screen.getByText('← Tüm aylar'))

  expect(await screen.findByText('Kasım 2026')).toBeDefined()
})
