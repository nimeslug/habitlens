import { useEffect, useState } from 'react'
import { fetchMonths, type MonthSummary } from './api.ts'

const MONTH_NAMES = [
  'Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran',
  'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık',
]

// Sayfa üç durumdan birinde olabilir; TypeScript her durumun ele alındığını kontrol eder.
type State =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; months: MonthSummary[] }

function App() {
  const [state, setState] = useState<State>({ status: 'loading' })

  useEffect(() => {
    fetchMonths()
      .then((months) => setState({ status: 'ready', months }))
      .catch((error: Error) => setState({ status: 'error', message: error.message }))
  }, [])

  return (
    <main>
      <h1>HabitLens</h1>
      {state.status === 'loading' && <p>Yükleniyor…</p>}
      {state.status === 'error' && (
        <p role="alert">API'ye ulaşılamadı ({state.message}). Sunucu çalışıyor mu?</p>
      )}
      {state.status === 'ready' && <MonthTable months={state.months} />}
    </main>
  )
}

function MonthTable({ months }: { months: MonthSummary[] }) {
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
              {MONTH_NAMES[m.month - 1]} {m.year}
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

export default App
