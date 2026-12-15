// API'nin döndürdüğü verinin şekilleri. FastAPI'deki pydantic modelleriyle aynı alanlar.

export interface MonthSummary {
  year: number
  month: number
  tracked_days: number
  untracked_days: number
  pending_days: number
}

export async function fetchMonths(): Promise<MonthSummary[]> {
  const response = await fetch('/api/months')
  if (!response.ok) {
    throw new Error(`API hatası: ${response.status}`)
  }
  return (await response.json()) as MonthSummary[]
}
