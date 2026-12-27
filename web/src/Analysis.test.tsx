import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.tsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const DATA: Record<string, unknown> = {
  '/api/months': [],
  '/api/analysis/days': [
    { date: '2026-02-09', tracking: 'tracked', done: 6, uncertain: 0, habits: 6 },
    { date: '2026-02-10', tracking: 'untracked', done: 0, uncertain: 0, habits: 0 },
    { date: '2026-02-11', tracking: 'tracked', done: 2, uncertain: 1, habits: 6 },
  ],
  '/api/analysis/trends': [
    { habit: 'exercise', name: 'Exercise', year: 2026, month: 1, done: 11, tracked_days: 31, rate_min: 0.355, rate_max: 0.355 },
    { habit: 'exercise', name: 'Exercise', year: 2026, month: 2, done: 16, tracked_days: 24, rate_min: 0.667, rate_max: 0.7 },
  ],
  '/api/analysis/sleep': [
    { date: '2026-02-09', hours: 7.5, below_chart: false, band: 'medium' },
    { date: '2026-02-11', hours: null, below_chart: true, band: 'short' },
  ],
  '/api/analysis/streaks': [
    { habit: 'coffee', name: 'Coffee', days: 15, start_date: '2026-03-01', end_date: '2026-03-15' },
  ],
  '/api/analysis/associations': [
    { habit: 'reading_book', name: 'Reading Book', then: 'coffee', then_name: 'Coffee', days: 120, habit_days: 60, confidence: 0.9, base_rate: 0.6, lift: 1.5, pooled_lift: 1.82, p_value: 0.0001, q_value: 0.002 },
  ],
  '/api/analysis/forecast': {
    date: '2026-12-01',
    skill: 0.135,
    tested_days: 2425,
    habits: [
      { habit: 'deep_work', name: 'Deep Work', probability: 0.72, average: 0.41, skill: 0.42, reliability: 'good', factors: [{ factor: 'weekday', effect: 0.9, value: 0 }, { factor: 'yesterday', effect: -0.3, value: 0 }] },
      { habit: 'exercise', name: 'Exercise', probability: 0.45, average: 0.46, skill: -0.01, reliability: 'none', factors: [{ factor: 'last_7_days', effect: 0.1, value: 0.43 }, { factor: 'sleep', effect: 0, value: null }] },
    ],
  },
  '/api/analysis/insights': [
    { kind: 'streak', habit: 'coffee', name: 'Coffee', direction: 'near_record', value: 12, baseline: 15, days: 12, q_value: null, other: null, other_name: null },
    { kind: 'sleep', habit: 'exercise', name: 'Exercise', direction: 'less', value: 0.2, baseline: 0.55, days: 30, q_value: 0.01, other: null, other_name: null },
    { kind: 'pairing', habit: 'care', name: 'Care', direction: 'together', value: 0.63, baseline: 0.38, days: 80, q_value: 0.001, other: 'deep_work', other_name: 'Deep Work' },
  ],
  '/api/analysis/sleep-effects': [
    { habit: 'water_gt_2l', name: 'Over 2 L water', short_days: 10, percent_after_short: 30, other_days: 74, percent_after_other: 66, difference: -36, effect: 'done less after short sleep' },
  ],
}

test('the analysis page shows every chart', async () => {
  vi.stubGlobal('fetch', vi.fn((url: string) => Promise.resolve(Response.json(DATA[url] ?? []))))
  render(<App />)
  fireEvent.click(screen.getByText('Analiz'))

  expect(await screen.findByText('Günlük tamamlama')).toBeDefined()
  expect(screen.getByTitle('2026-02-10: takip edilmedi')).toBeDefined()
  expect(screen.getByTitle('2026-02-11: 2/6 alışkanlık, 1 belirsiz')).toBeDefined()
  expect(screen.getByText('%67–70')).toBeDefined() // belirsiz hücreler: aralık
  expect(screen.getByText('15 gün')).toBeDefined()
  expect(screen.getByText('-36 puan')).toBeDefined()
  expect(screen.getByText('2026-02-11: 5 saatten az')).toBeDefined() // SVG <title>
  expect(screen.getByText('×1,50')).toBeDefined()
  expect(screen.getByText('Öne çıkanlar')).toBeDefined()
  expect(screen.getByText(/Coffee: 12 günlük seri devam ediyor \(rekor 15 gün\)/)).toBeDefined()
  expect(screen.getByText('Rekoruna 3 gün kaldı.')).toBeDefined()
  expect(screen.getByText(/kısa uykudan sonra Exercise %20, diğer günlerde %55/)).toBeDefined()
  expect(screen.getByText(/Care yaptığın günlerde Deep Work %63 \(beklenen %38\)/)).toBeDefined()
  expect(screen.getByText(/1 Aralık 2026 için/)).toBeDefined()
  expect(screen.getByText('%72 · genelde %41')).toBeDefined()
  expect(screen.getByText('Pazartesi ↑')).toBeDefined()
  expect(screen.getByText('dün yapılmadı ↓')).toBeDefined()
  expect(screen.getByText(/Tahmin edilemeyenler/)).toBeDefined()
  expect(screen.getByTitle('120 gün · ayları ayırmadan ×1,82 · q = 0.0020')).toBeDefined()
})
