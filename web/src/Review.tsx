import { type FormEvent, useCallback, useState } from 'react'
import {
  type AcceptResult,
  acceptDraft,
  createDraft,
  type DraftCheck,
  type DraftTable,
  deleteDraft,
  fetchDraft,
  fetchPhotos,
  overlayUrl,
  type PhotoStatus,
  reopenDraft,
  saveDraft,
  uploadPhoto,
} from './api.ts'
import { monthName } from './format.ts'
import { Show } from './Show.tsx'
import { useApi } from './useApi.ts'

interface MonthRef {
  year: number
  month: number
}

const STATUS_TEXT = { new: 'Sadece fotoğraf', draft: 'İnceleniyor', loaded: 'Yüklendi' }

function statusText(photo: PhotoStatus): string {
  return STATUS_TEXT[photo.status] + (photo.photo ? '' : ' (fotoğraf yok)')
}

// --- Fotoğraf listesi --------------------------------------------------------

export function PhotosPage({ onReview }: { onReview: (month: MonthRef) => void }) {
  const state = useApi(fetchPhotos)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Taslak üret ya da yüklenmiş ayı yeniden aç; başarılıysa inceleme ekranına geç.
  async function open(photo: PhotoStatus, action: typeof createDraft) {
    setBusy(`${photo.year}-${photo.month}`)
    setError(null)
    try {
      await action(photo.year, photo.month) // fotoğraf okunuyor, birkaç saniye sürebilir
      onReview(photo)
    } catch (e) {
      setError(`${monthName(photo.year, photo.month)}: ${(e as Error).message}`)
      setBusy(null)
    }
  }

  return (
    <>
      <h2>Fotoğraflar</h2>
      <UploadForm onReview={onReview} />
      {error && <p role="alert">{error}</p>}
      <Show state={state}>
        {(photos) =>
          photos.length === 0 ? (
            <p>Henüz fotoğraf yok. Yukarıdan bir ayın fotoğrafını yükleyebilirsin.</p>
          ) : (
            <table>
              <tbody>
                {photos.map((p) => (
                  <tr key={`${p.year}-${p.month}`}>
                    <td>{monthName(p.year, p.month)}</td>
                    <td>{statusText(p)}</td>
                    <td>
                      {p.status === 'new' && (
                        <button
                          type="button"
                          disabled={busy !== null}
                          onClick={() => open(p, createDraft)}
                        >
                          {busy === `${p.year}-${p.month}` ? 'Okunuyor…' : 'Taslak üret'}
                        </button>
                      )}
                      {p.status === 'draft' && (
                        <button type="button" onClick={() => onReview(p)}>
                          İncele
                        </button>
                      )}
                      {p.status === 'loaded' && (
                        <button
                          type="button"
                          disabled={busy !== null}
                          onClick={() => open(p, reopenDraft)}
                        >
                          {busy === `${p.year}-${p.month}` ? 'Açılıyor…' : 'Yeniden aç'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )
        }
      </Show>
    </>
  )
}

// Fotoğraf yükle, sonra okut: yeni ayda taslak üretilir, yüklenmiş ay yeniden açılır.
function UploadForm({ onReview }: { onReview: (month: MonthRef) => void }) {
  const [month, setMonth] = useState('') // "2026-12" (input type="month" biçimi)
  const [file, setFile] = useState<File | null>(null)
  const [step, setStep] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Dosya adı "2026-06.jpg" gibiyse ayı ondan doldur; yine de elle değiştirilebilir.
  function choose(selected: File | null) {
    setFile(selected)
    const match = selected?.name.match(/^(\d{4}-\d{2})\./)
    if (match) setMonth(match[1])
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!file || !month) return
    const [year, monthNumber] = month.split('-').map(Number)
    setError(null)
    try {
      setStep('Yükleniyor…')
      const status = await uploadPhoto(year, monthNumber, file)
      setStep('Okunuyor…') // okuyucu fotoğrafı okuyor, birkaç saniye sürebilir
      await (status.status === 'loaded' ? reopenDraft : createDraft)(year, monthNumber)
      onReview({ year, month: monthNumber })
    } catch (e) {
      setError((e as Error).message)
      setStep(null)
    }
  }

  return (
    <form className="upload" onSubmit={submit}>
      <label>
        Ay{' '}
        <input type="month" value={month} onChange={(e) => setMonth(e.target.value)} />
      </label>
      <label>
        Fotoğraf{' '}
        <input
          type="file"
          accept="image/*"
          onChange={(e) => choose(e.target.files?.[0] ?? null)}
        />
      </label>
      <button type="submit" disabled={step !== null || !file || !month}>
        {step ?? 'Yükle ve oku'}
      </button>
      {error && <p role="alert">{error}</p>}
    </form>
  )
}

// --- İnceleme -----------------------------------------------------------------

export function ReviewPage({ year, month, onDone }: MonthRef & { onDone: () => void }) {
  const load = useCallback(() => fetchDraft(year, month), [year, month])
  const state = useApi(load)
  return (
    <>
      <button type="button" className="link" onClick={onDone}>
        ← Fotoğraflar
      </button>
      <h2>{monthName(year, month)}: inceleme</h2>
      <Show state={state}>
        {(view) => (
          <ReviewEditor
            initial={view.table}
            initialCheck={view.check}
            image={view.image}
            onDone={onDone}
          />
        )}
      </Show>
    </>
  )
}

// Hücreye her tıklama bir sonraki işarete geçer: boş -> x -> ? -> boş
const NEXT_MARK: Record<string, string> = { '': 'x', x: '?', '?': '' }

function ReviewEditor({
  initial,
  initialCheck,
  image,
  onDone,
}: {
  initial: DraftTable
  initialCheck: DraftCheck
  image: boolean
  onDone: () => void
}) {
  const [table, setTable] = useState(initial)
  const [check, setCheck] = useState(initialCheck)
  const [dirty, setDirty] = useState(false) // kaydedilmemiş değişiklik var mı
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<AcceptResult | null>(null)
  const days = table.totals.map((_, i) => i + 1)

  function edit(change: (t: DraftTable) => DraftTable) {
    setTable(change(table))
    setDirty(true)
  }

  function editRow(index: number, change: (cells: string[], label: string) => [string[], string]) {
    edit((t) => ({
      ...t,
      rows: t.rows.map((r, i) => {
        if (i !== index) return r
        const [cells, label] = change(r.cells, r.label)
        return { ...r, cells, label }
      }),
    }))
  }

  const replaceAt = (values: string[], index: number, value: string) =>
    values.map((v, i) => (i === index ? value : v))

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const save = () =>
    run(async () => {
      const view = await saveDraft(table)
      setTable(view.table)
      setCheck(view.check)
      setDirty(false)
    })

  const accept = () => run(async () => setResult(await acceptDraft(table.year, table.month)))

  const remove = () =>
    run(async () => {
      if (window.confirm('Taslak silinsin mi? Fotoğraftan yeniden üretebilirsin.')) {
        await deleteDraft(table.year, table.month)
        onDone()
      }
    })

  if (result) {
    return (
      <section>
        <p>
          Yüklendi: {result.rows} satır, {result.cells} hücre, {result.sleep} uyku kaydı.
        </p>
        {result.unresolved.length > 0 && (
          <p role="alert">
            Hiçbir alışkanlığa bağlanamayan etiketler: {result.unresolved.join(', ')}.
            habits.yaml'a ekleyip ayı yeniden yükle.
          </p>
        )}
        <button type="button" onClick={onDone}>
          Fotoğraflara dön
        </button>
      </section>
    )
  }

  return (
    <>
      {image ? (
        <img
          className="overlay"
          src={overlayUrl(table.year, table.month)}
          alt="Okuyucunun gördükleri: X'ler yeşil kutuda, uyku noktaları kırmızı dairede"
        />
      ) : (
        <p className="warning">
          Bu ayın fotoğrafı yok; tabloyu kağıtla doğrudan karşılaştır.
        </p>
      )}

      <div className="grid-scroll">
        <table className="grid">
          <thead>
            <tr>
              <th>#</th>
              <th>Etiket</th>
              {days.map((d) => (
                <th key={d}>{d}</th>
              ))}
              <th>X</th>
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, index) => (
              <tr key={row.row}>
                <td>{row.row}</td>
                <td className="label">
                  <input
                    aria-label={`${row.row}. satırın etiketi`}
                    className={row.label.startsWith('?') ? 'unverified' : undefined}
                    value={row.label}
                    onChange={(e) => editRow(index, (cells) => [cells, e.target.value])}
                  />
                  {row.label.startsWith('?') && (
                    <button
                      type="button"
                      title="Kağıtla aynı: onayla"
                      aria-label={`${row.row}. satırın etiketini onayla`}
                      onClick={() => editRow(index, (cells, label) => [cells, label.slice(1)])}
                    >
                      ✓
                    </button>
                  )}
                </td>
                {row.cells.map((cell, day) => (
                  <td key={day}>
                    <button
                      type="button"
                      className={`cell mark-${cell === 'x' ? 'x' : cell === '?' ? 'q' : 'empty'}`}
                      aria-label={`${row.row}. satır, ${day + 1}. gün: ${cell || 'boş'}`}
                      onClick={() =>
                        editRow(index, (cells, label) => [
                          replaceAt(cells, day, NEXT_MARK[cell] ?? ''),
                          label,
                        ])
                      }
                    >
                      {cell}
                    </button>
                  </td>
                ))}
                <td>{row.cells.filter((c) => c === 'x').length}</td>
              </tr>
            ))}
            <tr>
              <td />
              <th>Total Points</th>
              {table.totals.map((value, day) => (
                <td key={day}>
                  <input
                    className="small"
                    aria-label={`${day + 1}. günün toplamı`}
                    value={value}
                    onChange={(e) =>
                      edit((t) => ({ ...t, totals: replaceAt(t.totals, day, e.target.value) }))
                    }
                  />
                </td>
              ))}
              <td />
            </tr>
            <tr>
              <td />
              <th>Uyku</th>
              {table.sleep.map((value, day) => (
                <td key={day}>
                  <input
                    className="small"
                    aria-label={`${day + 1}. günün uykusu`}
                    value={value}
                    onChange={(e) =>
                      edit((t) => ({ ...t, sleep: replaceAt(t.sleep, day, e.target.value) }))
                    }
                  />
                </td>
              ))}
              <td />
            </tr>
          </tbody>
        </table>
      </div>

      <label className="note">
        Not{' '}
        <input value={table.note} onChange={(e) => edit((t) => ({ ...t, note: e.target.value }))} />
      </label>

      <section className="check">
        {check.errors.map((m) => (
          <p key={m} className="error">
            {m}
          </p>
        ))}
        {check.warnings.map((m) => (
          <p key={m} className="warning">
            {m}
          </p>
        ))}
        {check.errors.length === 0 && check.warnings.length === 0 && <p>Sorun yok.</p>}
      </section>

      {error && <p role="alert">{error}</p>}
      <div className="actions">
        <button type="button" disabled={busy || !dirty} onClick={save}>
          Kaydet ve kontrol et
        </button>
        <button
          type="button"
          disabled={busy || dirty || check.errors.length > 0}
          title={dirty ? 'Önce kaydet' : undefined}
          onClick={accept}
        >
          Onayla ve yükle
        </button>
        <button type="button" className="danger" disabled={busy} onClick={remove}>
          Taslağı sil
        </button>
      </div>
    </>
  )
}
