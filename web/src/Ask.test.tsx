import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { AgentAnswer } from './api.ts'
import App from './App.tsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

// Sahte API: aylar listesi boş, /ask verilen cevabı ya da hatayı döndürür.
function mockApi(ask: Response) {
  const fetch = vi.fn((url: string, _init?: RequestInit) =>
    Promise.resolve(url === '/api/ask' ? ask : Response.json([])),
  )
  vi.stubGlobal('fetch', fetch)
  return fetch
}

async function askQuestion(question: string) {
  render(<App />)
  fireEvent.click(screen.getByText('Sor'))
  fireEvent.change(screen.getByLabelText('Soru'), { target: { value: question } })
  fireEvent.click(screen.getByRole('button', { name: 'Gönder' }))
}

const ANSWER: AgentAnswer = {
  answer: "Mart'ta en çok Coffee yaptın: 26/31 gün.",
  steps: [
    { tool: 'list_months', arguments: {}, error: false },
    { tool: 'month_completion', arguments: { month: 3 }, error: false },
  ],
  finished: true,
  seconds: 12.3,
}

test('shows the answer and the tools behind it', async () => {
  const fetch = mockApi(Response.json(ANSWER))

  await askQuestion("Mart'ta en çok ne yaptım?")

  expect(await screen.findByText(ANSWER.answer)).toBeDefined()
  expect(screen.getByText('Kullanılan araçlar (2) · 12.3 sn')).toBeDefined()
  expect(screen.getByText('→ month_completion({"month":3})')).toBeDefined()
  const [, init] = fetch.mock.calls.find(([url]) => url === '/api/ask') ?? []
  expect(JSON.parse(init?.body as string)).toEqual({ question: "Mart'ta en çok ne yaptım?" })
})

test('shows why the agent could not answer', async () => {
  mockApi(Response.json({ detail: 'Dil modeline ulaşılamadı' }, { status: 503 }))

  await askQuestion('Merhaba')

  expect((await screen.findByRole('alert')).textContent).toBe('Dil modeline ulaşılamadı')
})
