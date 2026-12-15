// API'nin döndürdüğü verinin şekilleri. FastAPI'deki pydantic modelleriyle aynı alanlar.

export interface MonthSummary {
  year: number
  month: number
  tracked_days: number
  untracked_days: number
  pending_days: number
}

export interface Completion {
  definition: string
  done: number
  uncertain: number
  tracked_days: number
  rate_min: number
  rate_max: number
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`/api${path}`)
  if (!response.ok) {
    throw new Error(`API hatası: ${response.status}`)
  }
  return (await response.json()) as T
}

export function fetchMonths(): Promise<MonthSummary[]> {
  return getJson('/months')
}

export function fetchCompletion(year: number, month: number): Promise<Completion[]> {
  return getJson(`/months/${year}/${month}/completion`)
}
