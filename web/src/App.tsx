import { type ReactNode, useCallback, useState } from 'react'
import { type Completion, fetchCompletion, fetchMonths, type MonthSummary } from './api.ts'
import { type Loadable, useApi } from './useApi.ts'

const MONTH_NAMES = [
  'Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran',
  'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık',
]

function monthName(year: number, month: number): string {
  return `${MONTH_NAMES[month - 1]} ${year}`
}

interface SelectedMonth {
  year: number
  month: number
}

function App() {
  const [selected, setSelected] = useState<SelectedMonth | null>(null)

  return (
    <main>
      <h1>HabitLens</h1>
      {selected === null ? (
        <MonthList onSelect={setSelected} />
      ) : (
        <MonthDetail {...selected} onBack={() => setSelected(null)} />
      )}
    </main>
  )
}

// Yükleniyor / hata durumlarını her sayfada aynı şekilde gösterir.
function Show<T>({
  state,
  children,
}: {
  state: Loadable<T>
  children: (data: T) => ReactNode
}) {
  if (state.status === 'loading') {
    return <p>Yükleniyor…</p>
  }
  if (state.status === 'error') {
    return <p role="alert">API'ye ulaşılamadı ({state.message}). Sunucu çalışıyor mu?</p>
  }
  return children(state.data)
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
            <td>{r.definition}</td>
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
