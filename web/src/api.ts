// API'nin döndürdüğü verinin şekilleri. FastAPI'deki modellerle aynı alanlar.

export interface MonthSummary {
  year: number
  month: number
  tracked_days: number
  untracked_days: number
  pending_days: number
}

export interface Completion {
  definition: string // tanımın kodu (slug)
  name: string // okunaklı adı
  done: number
  uncertain: number
  tracked_days: number
  rate_min: number
  rate_max: number
}

export interface PhotoStatus {
  year: number
  month: number
  status: 'new' | 'draft' | 'loaded'
  photo: boolean // fotoğrafı var mı
}

export interface DraftRow {
  row: number
  label: string
  cells: string[] // gün başına "x", "" ya da "?"
}

export interface DraftTable {
  year: number
  month: number
  rows: DraftRow[]
  totals: string[]
  sleep: string[]
  note: string
}

export interface DraftCheck {
  errors: string[] // yüklemeyi engeller
  warnings: string[] // bilgi: kağıda bakılmalı
}

export interface DraftView {
  table: DraftTable
  check: DraftCheck
  image: boolean // okuyucunun görseli var mı
}

export interface AcceptResult {
  rows: number
  cells: number
  sleep: number
  unresolved: string[]
}

export interface AgentStep {
  tool: string
  arguments: Record<string, unknown>
  error: boolean
}

export interface AgentAnswer {
  answer: string
  steps: AgentStep[] // cevabın hangi veriye dayandığı
  finished: boolean // false: ajan adım sınırına geldi
  seconds: number
}

export interface DayView {
  date: string // "2026-03-15"
  tracking: 'tracked' | 'untracked' | 'pending'
  done: number
  uncertain: number
  habits: number // o gün takip edilen alışkanlık sayısı
}

export interface TrendPoint {
  habit: string
  name: string
  year: number
  month: number
  done: number
  tracked_days: number
  rate_min: number
  rate_max: number
}

export interface Night {
  date: string
  hours: number | null // 5 saatin altındaysa kesin değer yok
  below_chart: boolean
  band: 'short' | 'medium' | 'long'
}

export interface Streak {
  habit: string
  name: string
  days: number
  start_date: string
  end_date: string
}

export interface SleepEffect {
  habit: string
  name: string
  short_days: number
  percent_after_short: number
  other_days: number
  percent_after_other: number
  difference: number
  effect: string
}

export interface AssociationRule {
  habit: string
  name: string
  then: string
  then_name: string
  days: number // ikisinin de takip edildiği gün
  habit_days: number // ilk alışkanlığın yapıldığı gün
  confidence: number // P(then | habit)
  base_rate: number // bağımsız olsaydı beklenen oran (ay içinde hesaplanır)
  lift: number // confidence / base_rate
  pooled_lift: number // ayları ayırmadan klasik lift
  p_value: number
  q_value: number // çoklu test düzeltmesinden sonra
}

// Bir sonraki gün tahmini (lojistik regresyon); faktör etkisi log-odds.
export interface Factor {
  factor: 'yesterday' | 'last_7_days' | 'yesterday_overall' | 'sleep' | 'weekday'
  effect: number // + olasılığı artırır, - azaltır
  value: number | null // dün 1/0, oranlar 0-1, haftanın günü 0 = pazartesi
}

export interface HabitOutlook {
  habit: string
  name: string
  probability: number
  average: number // genel yapılma oranı
  factors: Factor[]
  skill: number | null // ortalamaya göre beceri (geçmiş aylarda test edildi)
  reliability: 'good' | 'weak' | 'none' | 'unknown'
}

export interface Outlook {
  date: string | null
  skill: number
  tested_days: number
  habits: HabitOutlook[]
}

// Öneri motoru: kanıtıyla birlikte öne çıkan örüntüler (metinler arayüzde yazılır).
export interface Insight {
  kind: 'trend' | 'weekday' | 'sleep' | 'pairing' | 'streak'
  habit: string
  name: string
  direction: string
  value: number // oran; streak: devam eden seri (gün)
  baseline: number // karşılaştırma oranı; streak: rekor (gün)
  days: number
  q_value: number | null
  other: string | null
  other_name: string | null
}

export interface Analysis {
  days: DayView[]
  trends: TrendPoint[]
  sleep: Night[]
  streaks: Streak[]
  effects: SleepEffect[]
  associations: AssociationRule[]
  outlook: Outlook
  insights: Insight[]
}

// Hata cevabındaki açıklamayı (FastAPI: {"detail": ...}) kullanıcıya gösterilecek metne çevirir.
async function errorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (Array.isArray(body.detail)) return body.detail.join(' ')
    if (typeof body.detail === 'string') return body.detail
  } catch {
    // gövde JSON değil
  }
  return `API hatası: ${response.status}`
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`/api${path}`)
  if (!response.ok) {
    throw new Error(await errorMessage(response))
  }
  return (await response.json()) as T
}

// Veri değiştiren istekler (POST, PUT, DELETE).
async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    throw new Error(await errorMessage(response))
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

export function fetchMonths(): Promise<MonthSummary[]> {
  return getJson('/months')
}

export function fetchCompletion(year: number, month: number): Promise<Completion[]> {
  return getJson(`/months/${year}/${month}/completion`)
}

export function fetchPhotos(): Promise<PhotoStatus[]> {
  return getJson('/drafts')
}

export function fetchDraft(year: number, month: number): Promise<DraftView> {
  return getJson(`/drafts/${year}/${month}`)
}

// Ayın fotoğrafını yükler (varsa eskisinin yerine). Gövde: dosyanın kendisi.
export async function uploadPhoto(year: number, month: number, file: File): Promise<PhotoStatus> {
  const response = await fetch(`/api/drafts/${year}/${month}/photo`, {
    method: 'PUT',
    headers: { 'Content-Type': file.type || 'application/octet-stream' },
    body: file,
  })
  if (!response.ok) {
    throw new Error(await errorMessage(response))
  }
  return (await response.json()) as PhotoStatus
}

export function createDraft(year: number, month: number): Promise<DraftView> {
  return send('POST', `/drafts/${year}/${month}`)
}

// Yüklenmiş bir ayı yeniden incelemeye açar.
export function reopenDraft(year: number, month: number): Promise<DraftView> {
  return send('POST', `/drafts/${year}/${month}/reopen`)
}

export function saveDraft(table: DraftTable): Promise<DraftView> {
  return send('PUT', `/drafts/${table.year}/${table.month}`, table)
}

export function deleteDraft(year: number, month: number): Promise<void> {
  return send('DELETE', `/drafts/${year}/${month}`)
}

export function acceptDraft(year: number, month: number): Promise<AcceptResult> {
  return send('POST', `/drafts/${year}/${month}/accept`)
}

export function overlayUrl(year: number, month: number): string {
  return `/api/drafts/${year}/${month}/image`
}

// Ajana doğal dilde soru sorar. Cevap birkaç saniye ile yarım dakika arası sürebilir.
export function askAgent(question: string): Promise<AgentAnswer> {
  return send('POST', '/ask', { question })
}

// Analiz sayfasının bütün verisi; istekler aynı anda gönderilir.
export async function fetchAnalysis(): Promise<Analysis> {
  const [days, trends, sleep, streaks, effects, associations, outlook, insights] =
    await Promise.all([
    getJson<DayView[]>('/analysis/days'),
    getJson<TrendPoint[]>('/analysis/trends'),
    getJson<Night[]>('/analysis/sleep'),
    getJson<Streak[]>('/analysis/streaks'),
    getJson<SleepEffect[]>('/analysis/sleep-effects'),
    getJson<AssociationRule[]>('/analysis/associations'),
    getJson<Outlook>('/analysis/forecast'),
    getJson<Insight[]>('/analysis/insights'),
  ])
  return { days, trends, sleep, streaks, effects, associations, outlook, insights }
}

// --- Hata analizi -------------------------------------------------------------------

export type Mark = 'done' | 'not_done' | 'uncertain'

export interface CellInk {
  truth: Mark
  predicted: Mark
  ink: number // hücredeki mürekkep oranı
}

export interface CellError {
  row: number
  label: string
  day: number
  truth: Mark
  predicted: Mark
  ink: number
}

export interface ReaderScore {
  month: string // "2026-02" ya da toplam için "all"
  cells: number
  coverage: number
  accuracy: number
  precision: number
  recall: number
  confusion: { truth: Mark; predicted: Mark; count: number }[]
  errors: CellError[]
  sleep_compared: number
  sleep_mae: number
  sleep_bias: number
  sleep_close_enough: number
  sleep_below_agree: number
  sleep_below_mismatch: number
  sleep_missed: number
  sleep_extra: number
  sleep_errors: { day: number; truth: string; predicted: string }[]
}

export interface ReaderReport {
  months: ReaderScore[]
  total: ReaderScore | null
  skipped: string[]
  inks: CellInk[]
  not_done_below: number
  done_from: number
}

export function fetchReaderReport(): Promise<ReaderReport> {
  return getJson('/errors/reader')
}

export function cellImageUrl(month: string, row: number, day: number): string {
  return `/api/errors/reader/${month}/cells/${row}/${day}`
}
