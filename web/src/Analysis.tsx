import {
  type Analysis,
  type AssociationRule,
  type DayView,
  type Factor,
  fetchAnalysis,
  type HabitOutlook,
  type Insight,
  type Night,
  type Outlook,
  type SleepEffect,
  type Streak,
  type TrendPoint,
} from './api.ts'
import { monthName, shortMonth } from './format.ts'
import { Show } from './Show.tsx'
import { useApi } from './useApi.ts'

// Grafikler kütüphanesiz, düz SVG ve HTML. Renkler index.css'teki .viz değişkenlerinden.
// Her işaretin üzerine gelince <title> ile ayrıntı görünür.

export function AnalysisPage() {
  const state = useApi(fetchAnalysis)
  return (
    <div className="viz">
      <h2>Analiz</h2>
      <Show state={state}>{(data) => <Sections data={data} />}</Show>
    </div>
  )
}

function Sections({ data }: { data: Analysis }) {
  if (data.days.length === 0) {
    return <p>Henüz yüklenmiş ay yok.</p>
  }
  return (
    <>
      <section>
        <h3>Öne çıkanlar</h3>
        <Insights insights={data.insights} />
      </section>
      <section>
        <h3>Günlük tamamlama</h3>
        <p className="caption">Her kare bir gün: o gün takip edilen alışkanlıkların kaçı yapıldı.</p>
        <Calendar days={data.days} />
      </section>
      <section>
        <h3>Alışkanlıklar aydan aya</h3>
        <Trends points={data.trends} />
      </section>
      <section>
        <h3>Uyku</h3>
        <SleepChart nights={data.sleep} />
      </section>
      <section>
        <h3>En uzun seriler</h3>
        <Streaks streaks={data.streaks} />
      </section>
      <section>
        <h3>Kısa uykudan sonra</h3>
        <p className="caption">
          6 saatten kısa gecelerin ertesi günü, diğer günlere göre oran farkı (yüzde puan).
          Birlikte görülme, neden-sonuç anlamına gelmez.
        </p>
        <SleepEffects effects={data.effects} />
      </section>
      <section>
        <h3>Birlikte yapılan alışkanlıklar</h3>
        <p className="caption">
          Aynı gün birlikte (ya da birbirinin yerine) yapılanlar. Karşılaştırma her ayın kendi
          içinde yapılır; böylece "o ay her şey iyi gitti" etkisi ilişki sanılmaz. Sadece şansla
          açıklanamayacak kadar güçlü olanlar gösteriliyor (CMH testi, çoklu test düzeltmesiyle
          q &lt; 0,1).
        </p>
        <Associations rules={data.associations} />
      </section>
      <section>
        <h3>Yarın için tahmin</h3>
        <Forecast outlook={data.outlook} />
      </section>
    </>
  )
}

// --- Takvim ısı haritası -------------------------------------------------------

// Sıralı yeşil rampa: açık = az, koyu = çok (5 kademe).
const RAMP = ['var(--seq-1)', 'var(--seq-2)', 'var(--seq-3)', 'var(--seq-4)', 'var(--seq-5)']

function cellStyle(day: DayView): { className: string; fill?: string; label: string } {
  if (day.tracking === 'untracked') return { className: 'untracked', label: 'takip edilmedi' }
  if (day.tracking === 'pending' || day.habits === 0) return { className: 'empty', label: 'veri yok' }
  const share = day.done / day.habits
  const step = Math.min(RAMP.length - 1, Math.floor(share * RAMP.length))
  const unsure = day.uncertain ? `, ${day.uncertain} belirsiz` : ''
  return { className: 'tracked', fill: RAMP[step], label: `${day.done}/${day.habits} alışkanlık${unsure}` }
}

function Calendar({ days }: { days: DayView[] }) {
  const months = new Map<string, DayView[]>()
  for (const day of days) {
    const key = day.date.slice(0, 7)
    months.set(key, [...(months.get(key) ?? []), day])
  }
  return (
    <>
      <div className="calendar">
        {[...months].map(([key, monthDays]) => {
          const [year, month] = key.split('-').map(Number)
          return (
            <div className="calendar-row" key={key}>
              <span className="calendar-label">{monthName(year, month)}</span>
              {monthDays.map((day) => {
                const style = cellStyle(day)
                return (
                  <span
                    key={day.date}
                    className={`cell ${style.className}`}
                    style={style.fill ? { background: style.fill } : undefined}
                    title={`${day.date}: ${style.label}`}
                  />
                )
              })}
            </div>
          )
        })}
      </div>
      <div className="legend">
        <span>az</span>
        {RAMP.map((fill) => (
          <span key={fill} className="cell" style={{ background: fill }} />
        ))}
        <span>çok</span>
        <span className="cell untracked" /> <span>takip edilmedi</span>
      </div>
    </>
  )
}

// --- Alışkanlık trendleri: küçük çoklu grafikler (her alışkanlık kendi satırında) ----

const SPARK = { width: 220, height: 36, pad: 4 }

function Trends({ points }: { points: TrendPoint[] }) {
  const months = [...new Set(points.map((p) => p.year * 12 + p.month - 1))].sort((a, b) => a - b)
  const habits = new Map<string, TrendPoint[]>()
  for (const point of points) {
    habits.set(point.name, [...(habits.get(point.name) ?? []), point])
  }
  const x = (point: TrendPoint) => {
    const index = months.indexOf(point.year * 12 + point.month - 1)
    return SPARK.pad + (index / Math.max(1, months.length - 1)) * (SPARK.width - 2 * SPARK.pad)
  }
  const y = (rate: number) => SPARK.height - SPARK.pad - rate * (SPARK.height - 2 * SPARK.pad)

  return (
    <table className="trends">
      <thead>
        <tr>
          <th>Alışkanlık</th>
          <th>
            {shortMonth((months[0] % 12) + 1)} – {shortMonth((months[months.length - 1] % 12) + 1)}
          </th>
          <th className="number">Son ay</th>
        </tr>
      </thead>
      <tbody>
        {[...habits].map(([name, series]) => {
          // Ardışık olmayan aylar arasında çizgi kopar: veri olmayan ayı uydurmuyoruz.
          const segments: TrendPoint[][] = []
          for (const point of series) {
            const last = segments.at(-1)?.at(-1)
            const gap = last && point.year * 12 + point.month - (last.year * 12 + last.month) > 1
            if (!last || gap) segments.push([point])
            else segments[segments.length - 1].push(point)
          }
          const latest = series[series.length - 1]
          return (
            <tr key={name}>
              <td>{name}</td>
              <td>
                <svg width={SPARK.width} height={SPARK.height} role="img" aria-label={`${name} trendi`}>
                  {segments.map((segment) => (
                    <polyline
                      key={`${segment[0].year}-${segment[0].month}`}
                      className="series"
                      points={segment.map((p) => `${x(p)},${y(p.rate_min)}`).join(' ')}
                    />
                  ))}
                  {series.map((p) => (
                    <circle key={`${p.year}-${p.month}`} className="hit" cx={x(p)} cy={y(p.rate_min)} r={6}>
                      <title>
                        {`${monthName(p.year, p.month)}: ${p.done}/${p.tracked_days} gün (${percent(p)})`}
                      </title>
                    </circle>
                  ))}
                  <circle className="end" cx={x(latest)} cy={y(latest.rate_min)} r={3} />
                </svg>
              </td>
              <td className="number">{percent(latest)}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function percent(point: TrendPoint): string {
  const low = Math.round(point.rate_min * 100)
  const high = Math.round(point.rate_max * 100)
  return low === high ? `%${low}` : `%${low}–${high}`
}

// --- Uyku zaman çizelgesi -------------------------------------------------------

const SLEEP = { width: 680, height: 180, left: 36, right: 8, top: 8, bottom: 22 }
const HOURS = { min: 4, max: 10.5 }

function SleepChart({ nights }: { nights: Night[] }) {
  if (nights.length === 0) return <p>Uyku kaydı yok.</p>
  const day = (date: string) => Date.parse(date) / 86_400_000
  const first = day(nights[0].date)
  const span = Math.max(1, day(nights[nights.length - 1].date) - first)
  const x = (date: string) =>
    SLEEP.left + ((day(date) - first) / span) * (SLEEP.width - SLEEP.left - SLEEP.right)
  const y = (hours: number) =>
    SLEEP.top +
    ((HOURS.max - hours) / (HOURS.max - HOURS.min)) * (SLEEP.height - SLEEP.top - SLEEP.bottom)

  // Kesin değeri olan ve ardışık gecelerden çizgi parçaları; boşlukta çizgi kopar.
  const segments: Night[][] = []
  for (const night of nights) {
    const last = segments.at(-1)?.at(-1)
    if (night.hours === null) continue
    if (!last || day(night.date) - day(last.date) > 1) segments.push([night])
    else segments[segments.length - 1].push(night)
  }
  const monthStarts = nights.filter((n) => n.date.endsWith('-01'))

  return (
    <svg
      className="sleep"
      width={SLEEP.width}
      height={SLEEP.height}
      role="img"
      aria-label="Gece başına uyku süresi"
    >
      {[6, 8].map((h) => (
        <g key={h}>
          <line className="reference" x1={SLEEP.left} x2={SLEEP.width - SLEEP.right} y1={y(h)} y2={y(h)} />
          <text className="axis" x={SLEEP.left - 6} y={y(h) + 4} textAnchor="end">
            {h} sa
          </text>
        </g>
      ))}
      {monthStarts.map((n) => (
        <text key={n.date} className="axis" x={x(n.date)} y={SLEEP.height - 6}>
          {shortMonth(Number(n.date.slice(5, 7)))}
        </text>
      ))}
      {segments.map((segment) => (
        <polyline
          key={segment[0].date}
          className="series"
          points={segment.map((n) => `${x(n.date)},${y(n.hours ?? 0)}`).join(' ')}
        />
      ))}
      {nights.map((n) =>
        n.hours === null ? (
          <circle key={n.date} className="below" cx={x(n.date)} cy={y(4.5)} r={3}>
            <title>{`${n.date}: 5 saatten az`}</title>
          </circle>
        ) : (
          <circle key={n.date} className="hit" cx={x(n.date)} cy={y(n.hours)} r={4}>
            <title>{`${n.date}: ${n.hours} saat`}</title>
          </circle>
        ),
      )}
    </svg>
  )
}

// --- En uzun seriler: yatay çubuklar -------------------------------------------

function Streaks({ streaks }: { streaks: Streak[] }) {
  const longest = Math.max(1, ...streaks.map((s) => s.days))
  return (
    <div className="bars">
      {streaks.map((s) => (
        <div className="bar-row" key={s.habit}>
          <span className="bar-label">{s.name}</span>
          <span className="bar-track">
            <span className="bar" style={{ width: `${(s.days / longest) * 100}%` }} />
          </span>
          <span className="bar-value" title={`${s.start_date} – ${s.end_date}`}>
            {s.days} gün
          </span>
        </div>
      ))}
    </div>
  )
}

// --- Kısa uykudan sonra: ıraksak çubuklar (sıfırın iki yanı) -----------------------

function SleepEffects({ effects }: { effects: SleepEffect[] }) {
  const widest = Math.max(1, ...effects.map((e) => Math.abs(e.difference)))
  return (
    <div className="bars diverging">
      {effects.map((e) => {
        const side = e.effect.startsWith('done less') ? 'less' : e.effect.startsWith('done more') ? 'more' : 'same'
        const width = `${(Math.abs(e.difference) / widest) * 50}%`
        return (
          <div className="bar-row" key={e.habit}>
            <span className="bar-label">{e.name}</span>
            <span className="bar-track">
              <span className="zero" />
              <span
                className={`bar ${side}`}
                style={e.difference < 0 ? { right: '50%', width } : { left: '50%', width }}
              />
            </span>
            <span
              className="bar-value"
              title={`Kısa geceden sonra %${e.percent_after_short} (${e.short_days} gün), diğer günler %${e.percent_after_other} (${e.other_days} gün)`}
            >
              {e.difference > 0 ? '+' : ''}
              {e.difference} puan
              {e.short_days < 10 ? ' · az veri' : ''}
            </span>
          </div>
        )
      })}
    </div>
  )
}

// --- Birliktelik kuralları ------------------------------------------------------

// Türkçe yazım: 1,50
const times = (x: number) =>
  x.toLocaleString('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

function Associations({ rules }: { rules: AssociationRule[] }) {
  if (rules.length === 0) {
    return <p>Şansla açıklanamayacak kadar güçlü bir birliktelik bulunamadı.</p>
  }
  return (
    <table className="associations">
      <thead>
        <tr>
          <th>Şu yapılan günlerde…</th>
          <th>…bu</th>
          <th className="number">Oran</th>
          <th className="number">Beklenen</th>
          <th className="number">Kat</th>
        </tr>
      </thead>
      <tbody>
        {rules.map((r) => (
          <tr
            key={`${r.habit}-${r.then}`}
            title={`${r.days} gün · ayları ayırmadan ×${times(r.pooled_lift)} · q = ${r.q_value.toPrecision(2)}`}
          >
            <td>{r.name}</td>
            <td>{r.then_name}</td>
            <td className="number">%{Math.round(r.confidence * 100)}</td>
            <td className="number">%{Math.round(r.base_rate * 100)}</td>
            <td className="number">×{times(r.lift)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// --- Bir sonraki gün tahmini ------------------------------------------------------

const DAY_NAMES = ['Pazartesi', 'Salı', 'Çarşamba', 'Perşembe', 'Cuma', 'Cumartesi', 'Pazar']
const pct = (x: number) => `%${Math.round(x * 100)}`

function factorText(f: Factor): string {
  switch (f.factor) {
    case 'yesterday':
      return f.value === null ? 'dün bilinmiyor' : f.value === 1 ? 'dün yapıldı' : 'dün yapılmadı'
    case 'last_7_days':
      return f.value === null ? 'son 7 gün bilinmiyor' : `son 7 gün ${pct(f.value)}`
    case 'yesterday_overall':
      return f.value === null ? 'dünkü tempo bilinmiyor' : `dünkü genel tempo ${pct(f.value)}`
    case 'sleep':
      return 'uyku'
    case 'weekday':
      return DAY_NAMES[f.value ?? 0]
  }
}

const GROUPS: { reliability: HabitOutlook['reliability']; title: string }[] = [
  { reliability: 'good', title: 'Güvenilir tahminler' },
  { reliability: 'weak', title: 'Zayıf tahminler' },
  { reliability: 'unknown', title: 'Henüz test edilemeyenler (az geçmiş)' },
  { reliability: 'none', title: 'Tahmin edilemeyenler: model, genel orandan iyi değil' },
]

function longDate(iso: string): string {
  const [year, month, day] = iso.split('-').map(Number)
  return `${day} ${monthName(year, month)}`
}

function Forecast({ outlook }: { outlook: Outlook }) {
  if (!outlook.date || outlook.habits.length === 0) {
    return <p>Tahmin için yeterli geçmiş yok.</p>
  }
  return (
    <>
      <p className="caption">
        {longDate(outlook.date)} için her alışkanlığın yapılma olasılığı; çizgi o alışkanlığın genel
        oranı. Model her ayı sadece önceki aylarla eğitilerek test edildi: {outlook.tested_days} günde{' '}
        {outlook.skill > 0
          ? `genel orana göre ${pct(outlook.skill)} daha iyi tahmin etti.`
          : 'genel orandan daha iyi tahmin edemedi.'}{' '}
        Bu bir tahmin, yapman gereken bir şey değil.
      </p>
      {GROUPS.map(({ reliability, title }) => {
        const habits = outlook.habits.filter((h) => h.reliability === reliability)
        if (habits.length === 0) return null
        return (
          <div key={reliability} className={`bars outlook ${reliability}`}>
            <h4>{title}</h4>
            {habits.map((h) => (
              <div className="bar-row" key={h.habit}>
                <span className="bar-label">{h.name}</span>
                <span
                  className="bar-track"
                  title={h.skill === null ? undefined : `Test becerisi: ${pct(h.skill)}`}
                >
                  <span className="bar" style={{ width: `${h.probability * 100}%` }} />
                  <span className="average" style={{ left: `${h.average * 100}%` }} />
                </span>
                <span className="bar-value">
                  {pct(h.probability)} · genelde {pct(h.average)}
                </span>
                <span className="factors">
                  {h.factors.map((f) => (
                    <span
                      key={f.factor}
                      className={f.effect >= 0 ? 'more' : 'less'}
                      title={f.effect >= 0 ? 'olasılığı artırıyor' : 'olasılığı azaltıyor'}
                    >
                      {factorText(f)} {f.effect >= 0 ? '↑' : '↓'}
                    </span>
                  ))}
                </span>
              </div>
            ))}
          </div>
        )
      })}
    </>
  )
}

// --- Öne çıkanlar (öneri motoru) ----------------------------------------------------

const KIND_LABELS: Record<Insight['kind'], string> = {
  streak: 'Seri',
  trend: 'Eğilim',
  sleep: 'Uyku',
  weekday: 'Hafta sonu',
  pairing: 'Birlikte',
}

// Her içgörü: ne gözlendi (kanıt) ve denenebilecek küçük bir fikir.
function describe(i: Insight): { text: string; idea: string } {
  const [v, b] = [pct(i.value), pct(i.baseline)]
  switch (i.kind) {
    case 'streak': {
      const left = i.baseline - i.value
      return i.direction === 'record'
        ? { text: `${i.name}: ${i.value} günlük seri devam ediyor.`, idea: 'Bu, şimdiye kadarki en uzun serin.' }
        : {
            text: `${i.name}: ${i.value} günlük seri devam ediyor (rekor ${i.baseline} gün).`,
            idea: `Rekoruna ${left} gün kaldı.`,
          }
    }
    case 'trend':
      return i.direction === 'down'
        ? {
            text: `${i.name} son ayda ${v} (önceki aylarda ${b}).`,
            idea: 'Yapabildiğin günlerin ortak noktası ne? Orası bir ipucu olabilir.',
          }
        : {
            text: `${i.name} yükselişte: son ayda ${v} (önceki aylarda ${b}).`,
            idea: 'Neyin işe yaradığını not etmek, devam ettirmeyi kolaylaştırır.',
          }
    case 'sleep':
      return i.direction === 'less'
        ? {
            text: `6 saatten kısa uykudan sonra ${i.name} ${v}, diğer günlerde ${b}.`,
            idea: 'Kısa uykulu sabahlar için bu alışkanlığın kolay bir versiyonunu planlayabilirsin.',
          }
        : {
            text: `6 saatten kısa uykudan sonra ${i.name} daha sık: ${v}, diğer günlerde ${b}.`,
            idea: 'Belki kısa uykulu günlerin düzeni farklı; neden olduğuna bakmaya değer.',
          }
    case 'weekday':
      return i.direction === 'weekend_lower'
        ? {
            text: `${i.name} hafta sonları ${v}, hafta içi ${b}.`,
            idea: 'Hafta sonu bilinçli bir mola değilse, hafta sonuna özel daha küçük bir hedef işe yarayabilir.',
          }
        : {
            text: `${i.name} hafta sonları ${v}, hafta içi ${b}.`,
            idea: 'Hafta içi için daha kısa bir versiyon denenebilir.',
          }
    case 'pairing':
      return i.direction === 'together'
        ? {
            text: `${i.name} yaptığın günlerde ${i.other_name} ${v} (beklenen ${b}).`,
            idea: `${i.other_name} için ${i.name} ile aynı güne, hatta hemen ardına koymayı deneyebilirsin.`,
          }
        : {
            text: `${i.name} yaptığın günlerde ${i.other_name} ${v} (beklenen ${b}).`,
            idea: 'Birbirinin yerine mi geçiyorlar? Farklı günlere planlamak bilinçli bir seçim olabilir.',
          }
  }
}

function Insights({ insights }: { insights: Insight[] }) {
  if (insights.length === 0) {
    return <p>Şu an öne çıkan, yeterince güçlü bir örüntü yok.</p>
  }
  return (
    <>
      <ul className="insights">
        {insights.map((i) => {
          const { text, idea } = describe(i)
          return (
            <li
              key={`${i.kind}-${i.habit}-${i.other ?? ''}`}
              title={i.q_value === null ? undefined : `${i.days} gün · q = ${i.q_value.toPrecision(2)}`}
            >
              <span className="kind">{KIND_LABELS[i.kind]}</span>
              <span>
                {text} <span className="idea">{idea}</span>
              </span>
            </li>
          )
        })}
      </ul>
      <p className="caption">
        Seriler dışındakiler, şansla açıklanamayacak kadar güçlü (q &lt; 0,1) ve en az 15 puanlık
        bir fark olduğu için gösteriliyor; uyku ve hafta sonu karşılaştırmaları ay içinde yapılır.
        Bunlar verindeki örüntüler: neden-sonuç ilişkisi göstermez ve tıbbi tavsiye değildir.
      </p>
    </>
  )
}
