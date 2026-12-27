import { type CellInk, cellImageUrl, fetchReaderReport, type Mark, type ReaderReport, type ReaderScore } from './api.ts'
import { monthName } from './format.ts'
import { Show } from './Show.tsx'
import { useApi } from './useApi.ts'

// Hata analizi: okuyucu elle aktarılmış aylarda nerede ve neden yanıldı?

const MARK_NAMES: Record<Mark, string> = { done: 'X', not_done: 'boş', uncertain: 'belirsiz' }
const pct = (x: number) => `%${(x * 100).toLocaleString('tr-TR', { maximumFractionDigits: 1 })}`
const num = (x: number, digits = 2) =>
  x.toLocaleString('tr-TR', { minimumFractionDigits: digits, maximumFractionDigits: digits })

function label(month: string): string {
  const [year, m] = month.split('-').map(Number)
  return monthName(year, m)
}

export function ErrorsPage() {
  const state = useApi(fetchReaderReport)
  return (
    <div className="viz">
      <h2>Hata analizi</h2>
      <Show state={state}>{(report) => <Reader report={report} />}</Show>
    </div>
  )
}

function Reader({ report }: { report: ReaderReport }) {
  const total = report.total
  if (!total) {
    return (
      <p>
        Değerlendirilecek ay yok. Elle aktarılmış aylar <code>data/private/sheets</code>, düzleştirilmiş
        fotoğrafları <code>data/private/rectified</code> içinde olmalı.
      </p>
    )
  }
  return (
    <>
      <section>
        <h3>Fotoğraf okuyucu</h3>
        <p className="caption">
          Okuyucunun kararları, doğru cevabı bilinen {report.months.length} ayla (
          {report.months.map((m) => label(m.month)).join(', ')}) karşılaştırıldı: {total.cells} hücre.
          Doğru cevap ya elle aktarılmış bir test ayından ya da incelemeden geçmiş bir aydan
          geliyor. İncelemede okuyucunun önerisinden başlandığı için orada gözden kaçan bir hata
          bu sayfada da görünmez; bağımsız ölçüm için test aylarına bakmak gerekir.
        </p>
        <Tiles score={total} />
      </section>
      <section>
        <h3>Karışıklık matrisi</h3>
        <p className="caption">Satırlar kağıttaki gerçek durum, sütunlar okuyucunun kararı.</p>
        <Confusion score={total} />
      </section>
      <section>
        <h3>Mürekkep oranı ve eşikler</h3>
        <p className="caption">
          Okuyucu her hücrede mürekkep oranına bakar: {num(report.not_done_below)} altı boş,{' '}
          {num(report.done_from)} ve üstü X, arası belirsiz (gri bant; insana bırakılır). Kırmızı:
          yanlış okunan, açık gri: belirsiz bırakılan hücreler. Dikey eksen karekök ölçekli; az sayıdaki hücre de görünsün diye.
        </p>
        <InkHistogram inks={report.inks} low={report.not_done_below} high={report.done_from} truth="done" />
        <InkHistogram inks={report.inks} low={report.not_done_below} high={report.done_from} truth="not_done" />
      </section>
      <section>
        <h3>Yanlış okunan hücreler</h3>
        <ErrorCells months={report.months} />
      </section>
      <section>
        <h3>Uyku grafiği</h3>
        <SleepErrors months={report.months} total={total} />
      </section>
      {report.skipped.length > 0 && (
        <p className="caption">Değerlendirilemeyen: {report.skipped.join('; ')}</p>
      )}
    </>
  )
}

function Tiles({ score }: { score: ReaderScore }) {
  const tiles = [
    { value: pct(score.accuracy), name: 'Doğruluk', note: 'karar verdiği hücrelerde' },
    { value: pct(score.recall), name: "X'leri bulma", note: 'gerçek X’lerin kaçını buldu (recall)' },
    { value: pct(score.precision), name: 'X dediklerinde haklı', note: 'precision' },
    { value: pct(score.coverage), name: 'Kapsama', note: 'kendisinin karar verdiği hücreler' },
    {
      value: score.sleep_compared ? `${num(score.sleep_mae)} sa` : '—',
      name: 'Uyku hatası',
      note: 'ortalama mutlak hata',
    },
  ]
  return (
    <div className="tiles">
      {tiles.map((t) => (
        <div className="tile" key={t.name}>
          <span className="tile-value">{t.value}</span>
          <span className="tile-name">{t.name}</span>
          <span className="tile-note">{t.note}</span>
        </div>
      ))}
    </div>
  )
}

function Confusion({ score }: { score: ReaderScore }) {
  const count = (truth: Mark, predicted: Mark) =>
    score.confusion.find((c) => c.truth === truth && c.predicted === predicted)?.count ?? 0
  const columns: Mark[] = ['done', 'not_done', 'uncertain']
  return (
    <table className="confusion">
      <thead>
        <tr>
          <th>Gerçek \ Okunan</th>
          {columns.map((c) => (
            <th key={c} className="number">
              {MARK_NAMES[c]}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {(['done', 'not_done'] as Mark[]).map((truth) => (
          <tr key={truth}>
            <th scope="row">{MARK_NAMES[truth]}</th>
            {columns.map((predicted) => {
              const n = count(truth, predicted)
              const kind = predicted === truth ? 'right' : predicted === 'uncertain' ? 'unsure' : 'wrong'
              return (
                <td key={predicted} className={`number ${n > 0 ? kind : ''}`}>
                  {n}
                </td>
              )
            })}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// --- Mürekkep histogramı: her gerçek sınıf için ayrı panel (küçük çoklu grafik) -----

const BIN = 0.01
const WIDTH = 640
const HEIGHT = 110
const PAD = { left: 36, right: 8, top: 18, bottom: 22 }

function InkHistogram({
  inks,
  low,
  high,
  truth,
}: {
  inks: CellInk[]
  low: number
  high: number
  truth: Mark
}) {
  const cells = inks.filter((c) => c.truth === truth)
  const maxInk = Math.max(0.2, ...inks.map((c) => c.ink))
  const bins = Math.ceil(maxInk / BIN)
  // Her kutuda üç parça: doğru okunan, belirsiz (insana bırakılan), yanlış okunan.
  const right = new Array<number>(bins).fill(0)
  const unsure = new Array<number>(bins).fill(0)
  const wrong = new Array<number>(bins).fill(0)
  for (const c of cells) {
    const i = Math.min(bins - 1, Math.floor(c.ink / BIN))
    if (c.predicted === truth) right[i] += 1
    else if (c.predicted === 'uncertain') unsure[i] += 1
    else wrong[i] += 1
  }
  const top = Math.max(1, ...right.map((r, i) => r + unsure[i] + wrong[i]))
  const plotW = WIDTH - PAD.left - PAD.right
  const plotH = HEIGHT - PAD.top - PAD.bottom
  const x = (ink: number) => PAD.left + (ink / (bins * BIN)) * plotW
  const y = (n: number) => PAD.top + plotH - Math.sqrt(n / top) * plotH
  const barW = plotW / bins - 2 // çubuklar arasında 2 px boşluk
  const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0)
  const errors = sum(wrong)
  const unsureCount = sum(unsure)
  const title = truth === 'done' ? 'Gerçekte X olan hücreler' : 'Gerçekte boş olan hücreler'
  return (
    <figure className="ink">
      <figcaption>
        {title}: {cells.length} hücre, {errors} yanlış, {unsureCount} belirsiz
      </figcaption>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={`${title} mürekkep oranı histogramı`}>
        <rect className="band" x={x(low)} y={PAD.top} width={x(high) - x(low)} height={plotH} />
        {right.map((r, i) => {
          const [u, w] = [unsure[i], wrong[i]]
          const bx = PAD.left + i * (plotW / bins) + 1
          const parts = [`${r + u + w} hücre`, w ? `${w} yanlış` : '', u ? `${u} belirsiz` : '']
          const label = `mürekkep ${num(i * BIN)}–${num((i + 1) * BIN)}: ${parts.filter(Boolean).join(', ')}`
          return (
            <g key={i}>
              <title>{label}</title>
              {r > 0 && <rect className={`bar-${truth}`} x={bx} width={barW} y={y(r)} height={y(0) - y(r)} />}
              {u > 0 && (
                <rect className="bar-unsure" x={bx} width={barW} y={y(r + u)} height={y(r) - y(r + u)} />
              )}
              {w > 0 && (
                <rect className="bar-wrong" x={bx} width={barW} y={y(r + u + w)} height={y(r + u) - y(r + u + w)} />
              )}
            </g>
          )
        })}
        {[low, high].map((t) => (
          <g key={t}>
            <line className="threshold" x1={x(t)} x2={x(t)} y1={PAD.top - 4} y2={PAD.top + plotH} />
            <text className="axis" x={x(t)} y={PAD.top - 6} textAnchor="middle">
              {num(t)}
            </text>
          </g>
        ))}
        <line className="baseline" x1={PAD.left} x2={WIDTH - PAD.right} y1={y(0)} y2={y(0)} />
        {Array.from({ length: Math.floor(bins * BIN * 10) + 1 }, (_, k) => k / 10).map((t) => (
          <text key={t} className="axis" x={x(t)} y={HEIGHT - 6} textAnchor="middle">
            {num(t, 1)}
          </text>
        ))}
        <text className="axis" x={PAD.left - 6} y={PAD.top + 4} textAnchor="end">
          {top}
        </text>
      </svg>
    </figure>
  )
}

function ErrorCells({ months }: { months: ReaderScore[] }) {
  const errors = months.flatMap((m) => m.errors.map((e) => ({ ...e, month: m.month })))
  if (errors.length === 0) return <p>Yanlış okunan hücre yok.</p>
  return (
    <>
      <p className="caption">
        Okuyucunun hücrede gördüğü görüntü. Çoğu hata silinmiş işaretler ve lekelerden geliyor; aylık
        incelemede Total Points kontrolü bunları yakalıyor.
      </p>
      <div className="error-cells">
        {errors.map((e) => (
          <figure key={`${e.month}-${e.row}-${e.day}`} className="error-cell">
            <img src={cellImageUrl(e.month, e.row, e.day)} alt={`${e.label}, ${e.day}. gün`} />
            <figcaption>
              <strong>
                {label(e.month)} · {e.label || `${e.row}. satır`} · {e.day}. gün
              </strong>
              <span>
                Gerçek {MARK_NAMES[e.truth]}, okunan {MARK_NAMES[e.predicted]} (mürekkep {num(e.ink, 3)})
              </span>
            </figcaption>
          </figure>
        ))}
      </div>
    </>
  )
}

function SleepErrors({ months, total }: { months: ReaderScore[]; total: ReaderScore }) {
  const rows = months.flatMap((m) => m.sleep_errors.map((e) => ({ ...e, month: m.month })))
  return (
    <>
      <p className="caption">
        {total.sleep_compared} gece saatle karşılaştırıldı: ortalama hata {num(total.sleep_mae)} sa, sapma{' '}
        {total.sleep_bias >= 0 ? '+' : ''}
        {num(total.sleep_bias)} sa, ±0,5 sa içinde {pct(total.sleep_close_enough)}. "5 saatten az"
        kayıtları: {total.sleep_below_agree} uyuştu, {total.sleep_below_mismatch} uyuşmadı; {total.sleep_missed}{' '}
        kaçırıldı, {total.sleep_extra} fazladan bulundu.
      </p>
      {rows.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Ay</th>
              <th className="number">Gün</th>
              <th className="number">Gerçek</th>
              <th className="number">Okunan</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.month}-${r.day}`}>
                <td>{label(r.month)}</td>
                <td className="number">{r.day}</td>
                <td className="number">{r.truth}</td>
                <td className="number">{r.predicted}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
