import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { DraftTable, DraftView } from './api.ts'
import App from './App.tsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

interface Call {
  method: string
  url: string
  body: unknown
}

// Sahte API: "YÖNTEM adres" -> cevap. Cevap bir fonksiyonsa gönderilen gövdeyle çağrılır.
function mockApi(routes: Record<string, unknown>): Call[] {
  const calls: Call[] = []
  const fetch = vi.fn((url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body
    calls.push({ method, url, body })
    const route = routes[`${method} ${url}`]
    if (route === undefined) {
      return Promise.resolve(new Response(null, { status: 404 }))
    }
    const data = typeof route === 'function' ? route(body) : route
    return Promise.resolve(Response.json(data))
  })
  vi.stubGlobal('fetch', fetch)
  return calls
}

const empty = (n: number) => Array<string>(n).fill('')

// Şubat taslağı: 1. satırın etiketi önerilmiş (?Workout), 1. gün X okunmuş.
const TABLE: DraftTable = {
  year: 2026,
  month: 2,
  rows: [
    { row: 1, label: '?Workout', cells: ['x', ...empty(27)] },
    { row: 2, label: '', cells: empty(28) },
  ],
  totals: empty(28),
  sleep: ['7.5', ...empty(27)],
  note: '',
}

const DRAFT: DraftView = {
  table: TABLE,
  check: { errors: ['Doğrulanmamış etiket, satır 1'], warnings: [] },
  image: true,
}

async function openPhotos() {
  render(<App />)
  fireEvent.click(screen.getByText('Fotoğraflar'))
}

test('lists photos and makes a draft from a new one', async () => {
  const calls = mockApi({
    'GET /api/months': [],
    'GET /api/drafts': [
      { year: 2026, month: 2, status: 'new', photo: true },
      { year: 2026, month: 7, status: 'loaded', photo: true },
    ],
    'POST /api/drafts/2026/2': DRAFT,
    'GET /api/drafts/2026/2': DRAFT,
  })
  await openPhotos()

  expect(await screen.findByText('Sadece fotoğraf')).toBeDefined()
  expect(screen.getByText('Yüklendi')).toBeDefined()

  fireEvent.click(screen.getByText('Taslak üret'))

  expect(await screen.findByRole('heading', { name: 'Şubat 2026: inceleme' })).toBeDefined()
  expect(await screen.findByText('Doğrulanmamış etiket, satır 1')).toBeDefined()
  expect(calls.map((c) => `${c.method} ${c.url}`)).toContain('POST /api/drafts/2026/2')
})

test('review: verify a label, fix a cell, save, then accept', async () => {
  const calls = mockApi({
    'GET /api/months': [],
    'GET /api/drafts': [{ year: 2026, month: 2, status: 'draft', photo: true }],
    'GET /api/drafts/2026/2': DRAFT,
    'PUT /api/drafts/2026/2': (table: DraftTable) => ({
      table,
      check: { errors: [], warnings: ['2. gün: kağıtta toplam 2, taslakta 1 X'] },
      image: true,
    }),
    'POST /api/drafts/2026/2/accept': { rows: 1, cells: 28, sleep: 1, unresolved: [] },
  })
  await openPhotos()
  fireEvent.click(await screen.findByText('İncele'))
  const accept = (await screen.findByText('Onayla ve yükle')) as HTMLButtonElement
  expect(accept.disabled).toBe(true) // doğrulanmamış etiket var

  fireEvent.click(screen.getByLabelText('1. satırın etiketini onayla'))
  fireEvent.click(screen.getByLabelText('1. satır, 2. gün: boş')) // boş -> x
  fireEvent.change(screen.getByLabelText('2. günün toplamı'), { target: { value: '2' } })

  expect(accept.disabled).toBe(true) // kaydedilmemiş değişiklik var
  fireEvent.click(screen.getByText('Kaydet ve kontrol et'))

  expect(await screen.findByText('2. gün: kağıtta toplam 2, taslakta 1 X')).toBeDefined()
  const saved = calls.find((c) => c.method === 'PUT')?.body as DraftTable
  expect(saved.rows[0].label).toBe('Workout')
  expect(saved.rows[0].cells.slice(0, 2)).toEqual(['x', 'x'])
  expect(saved.totals[1]).toBe('2')
  expect(accept.disabled).toBe(false) // uyarılar yüklemeyi engellemez

  fireEvent.click(accept)

  expect(await screen.findByText('Yüklendi: 1 satır, 28 hücre, 1 uyku kaydı.')).toBeDefined()
})



test('reopens a loaded month whose photo is lost', async () => {
  const loaded: DraftView = {
    table: { ...TABLE, rows: [{ row: 1, label: 'Workout', cells: ['x', ...empty(27)] }] },
    check: { errors: [], warnings: [] },
    image: false,
  }
  const calls = mockApi({
    'GET /api/months': [],
    'GET /api/drafts': [{ year: 2026, month: 2, status: 'loaded', photo: false }],
    'POST /api/drafts/2026/2/reopen': loaded,
    'GET /api/drafts/2026/2': loaded,
  })
  await openPhotos()

  expect(await screen.findByText('Yüklendi (fotoğraf yok)')).toBeDefined()
  fireEvent.click(screen.getByText('Yeniden aç'))

  expect(await screen.findByText(/fotoğrafı yok/)).toBeDefined() // görsel yerine uyarı
  expect(screen.queryByRole('img')).toBeNull()
  expect((screen.getByLabelText('1. satırın etiketi') as HTMLInputElement).value).toBe('Workout')
  expect(calls.map((c) => `${c.method} ${c.url}`)).toContain('POST /api/drafts/2026/2/reopen')
})

test('uploads a photo and opens its draft', async () => {
  const calls = mockApi({
    'GET /api/months': [],
    'GET /api/drafts': [],
    'PUT /api/drafts/2026/2/photo': { year: 2026, month: 2, status: 'new', photo: true },
    'POST /api/drafts/2026/2': DRAFT,
    'GET /api/drafts/2026/2': DRAFT,
  })
  await openPhotos()
  const photo = new File(['jpeg'], 'subat.jpg', { type: 'image/jpeg' })

  fireEvent.change(screen.getByLabelText('Ay'), { target: { value: '2026-02' } })
  fireEvent.change(screen.getByLabelText('Fotoğraf'), { target: { files: [photo] } })
  fireEvent.click(screen.getByText('Yükle ve oku'))

  expect(await screen.findByText('Şubat 2026: inceleme')).toBeDefined()
  const upload = calls.find((c) => c.method === 'PUT')
  expect(upload?.url).toBe('/api/drafts/2026/2/photo')
  expect(upload?.body).toBe(photo) // dosyanın kendisi gönderiliyor
  expect(calls.map((c) => `${c.method} ${c.url}`)).toContain('POST /api/drafts/2026/2')
})

test('fills the month from a file name like 2026-06.jpg', async () => {
  mockApi({ 'GET /api/months': [], 'GET /api/drafts': [] })
  await openPhotos()

  fireEvent.change(screen.getByLabelText('Fotoğraf'), {
    target: { files: [new File(['jpeg'], '2026-06.jpg', { type: 'image/jpeg' })] },
  })

  expect((screen.getByLabelText('Ay') as HTMLInputElement).value).toBe('2026-06')
  expect((screen.getByText('Yükle ve oku') as HTMLButtonElement).disabled).toBe(false)
})
