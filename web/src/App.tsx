import { useCallback, useState } from 'react'
import { AnalysisPage } from './Analysis.tsx'
import { type Completion, fetchCompletion, fetchMonths, type MonthSummary } from './api.ts'
import { AskPage } from './Ask.tsx'
import { ErrorsPage } from './Errors.tsx'
import { monthName } from './format.ts'
import { PhotosPage, ReviewPage } from './Review.tsx'
import { Show } from './Show.tsx'
import { useApi } from './useApi.ts'

interface SelectedMonth {
  year: number
  month: number
}

// Uygulamanın sayfaları; her biri kendi verisini taşır.
type Page =
  | { name: 'months' }
  | ({ name: 'month' } & SelectedMonth)
  | { name: 'photos' }
  | ({ name: 'review' } & SelectedMonth)
  | { name: 'ask' }
  | { name: 'analysis' }
  | { name: 'errors' }

function App() {
  const [page, setPage] = useState<Page>({ name: 'months' })

  return (
    <main className={page.name === 'review' ? 'wide' : undefined}>
      <header>
        <h1>HabitLens</h1>
        <nav>
          <button type="button" className="link" onClick={() => setPage({ name: 'months' })}>
            Aylar
          </button>
          <button type="button" className="link" onClick={() => setPage({ name: 'analysis' })}>
            Analiz
          </button>
          <button type="button" className="link" onClick={() => setPage({ name: 'photos' })}>
            Fotoğraflar
          </button>
          <button type="button" className="link" onClick={() => setPage({ name: 'ask' })}>
            Sor
          </button>
          <button type="button" className="link" onClick={() => setPage({ name: 'errors' })}>
            Hatalar
          </button>
        </nav>
      </header>
      {page.name === 'months' && (
        <MonthList onSelect={(m) => setPage({ name: 'month', ...m })} />
      )}
      {page.name === 'month' && (
        <MonthDetail
          year={page.year}
          month={page.month}
          onBack={() => setPage({ name: 'months' })}
        />
      )}
      {page.name === 'photos' && (
        <PhotosPage onReview={(m) => setPage({ name: 'review', year: m.year, month: m.month })} />
      )}
      {page.name === 'review' && (
        <ReviewPage
          year={page.year}
          month={page.month}
          onDone={() => setPage({ name: 'photos' })}
        />
      )}
      {page.name === 'ask' && <AskPage />}
      {page.name === 'analysis' && <AnalysisPage />}
      {page.name === 'errors' && <ErrorsPage />}
    </main>
  )
}

function MonthList({ onSelect }: { onSelect: (month: SelectedMonth) => void }) {
  const state = useApi(fetchMonths)
  return <Show state={state}>{(months) => <MonthTable months={months} onSelect={onSelect} />}</Show>
}

function MonthTable({
  months,
  onSelect,
}: {
  months: MonthSummary[]
  onSelect: (month: SelectedMonth) => void
}) {
  if (months.length === 0) {
    return <p>Henüz yüklenmiş ay yok.</p>
  }
  return (
    <table>
      <thead>
        <tr>
          <th>Ay</th>
          <th>Takip edilen</th>
          <th>Takip edilmeyen</th>
          <th>Henüz gelmeyen</th>
        </tr>
      </thead>
      <tbody>
        {months.map((m) => (
          <tr key={`${m.year}-${m.month}`}>
            <td>
              <button
                type="button"
                className="link"
                onClick={() => onSelect({ year: m.year, month: m.month })}
              >
                {monthName(m.year, m.month)}
              </button>
            </td>
            <td>{m.tracked_days}</td>
            <td>{m.untracked_days}</td>
            <td>{m.pending_days}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function MonthDetail({ year, month, onBack }: SelectedMonth & { onBack: () => void }) {
  // useCallback: aynı ay için aynı fonksiyon; ay değişince yenisi (ve yeni istek)
  const load = useCallback(() => fetchCompletion(year, month), [year, month])
  const state = useApi(load)
  return (
    <>
      <button type="button" className="link" onClick={onBack}>
        ← Tüm aylar
      </button>
      <h2>{monthName(year, month)}</h2>
      <Show state={state}>{(rows) => <CompletionTable rows={rows} />}</Show>
    </>
  )
}

function percent(rate: number): string {
  return `${Math.round(rate * 100)}%`
}

function CompletionTable({ rows }: { rows: Completion[] }) {
  if (rows.length === 0) {
    return <p>Bu ayda bir tanıma bağlı satır yok.</p>
  }
  return (
    <table>
      <thead>
        <tr>
          <th>Alışkanlık</th>
          <th>Yapılan</th>
          <th>Oran</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.definition}>
            <td>{r.name}</td>
            <td>
              {r.done}/{r.tracked_days}
            </td>
            <td>
              <span className="bar" aria-hidden="true">
                <span className="fill" style={{ width: percent(r.rate_min) }} />
                <span
                  className="maybe"
                  style={{ width: percent(r.rate_max - r.rate_min) }}
                />
              </span>
              {/* Emin olunmayan hücreler varsa oran bir aralıktır */}
              <span className="pct">
                {r.uncertain > 0
                  ? `${percent(r.rate_min)}–${percent(r.rate_max)}`
                  : percent(r.rate_min)}
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default App
