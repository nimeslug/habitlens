import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.tsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const SCORE = {
  cells: 4,
  coverage: 0.75,
  accuracy: 0.6667,
  precision: 0.5,
  recall: 1,
  confusion: [
    { truth: 'done', predicted: 'done', count: 1 },
    { truth: 'not_done', predicted: 'done', count: 1 },
    { truth: 'not_done', predicted: 'not_done', count: 1 },
    { truth: 'not_done', predicted: 'uncertain', count: 1 },
  ],
  sleep_compared: 2,
  sleep_mae: 0.25,
  sleep_bias: -0.25,
  sleep_close_enough: 1,
  sleep_below_agree: 1,
  sleep_below_mismatch: 0,
  sleep_missed: 1,
  sleep_extra: 0,
}

const REPORT = {
  months: [
    {
      ...SCORE,
      month: '2026-02',
      errors: [{ row: 3, label: 'Coffee', day: 12, truth: 'not_done', predicted: 'done', ink: 0.091 }],
      sleep_errors: [{ day: 9, truth: '7', predicted: '-' }],
    },
  ],
  total: { ...SCORE, month: 'all', errors: [], sleep_errors: [] },
  skipped: ['2026-03: düzleştirilmiş fotoğraf yok'],
  inks: [
    { truth: 'done', predicted: 'done', ink: 0.2 },
    { truth: 'not_done', predicted: 'done', ink: 0.091 },
    { truth: 'not_done', predicted: 'not_done', ink: 0.01 },
    { truth: 'not_done', predicted: 'uncertain', ink: 0.05 },
  ],
  not_done_below: 0.03,
  done_from: 0.08,
}

test('the errors page shows scores, the confusion matrix and misread cells', async () => {
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(Response.json(REPORT))))
  render(<App />)
  fireEvent.click(screen.getByText('Hatalar'))

  expect(await screen.findByText('Hata analizi')).toBeDefined()
  expect(screen.getByText('%66,7')).toBeDefined() // doğruluk
  expect(screen.getByText('Gerçekte boş olan hücreler: 3 hücre, 1 yanlış, 1 belirsiz')).toBeDefined()
  expect(screen.getByText('Şubat 2026 · Coffee · 12. gün')).toBeDefined()
  expect(screen.getByText('Gerçek boş, okunan X (mürekkep 0,091)')).toBeDefined()
  expect(screen.getByAltText('Coffee, 12. gün').getAttribute('src')).toBe(
    '/api/errors/reader/2026-02/cells/3/12',
  )
  expect(screen.getByText(/Değerlendirilemeyen: 2026-03/)).toBeDefined()
})

test('without hand-labelled months the page explains what is needed', async () => {
  const empty = { ...REPORT, months: [], total: null, inks: [], skipped: [] }
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(Response.json(empty))))
  render(<App />)
  fireEvent.click(screen.getByText('Hatalar'))

  expect(await screen.findByText(/Değerlendirilecek ay yok/)).toBeDefined()
})
