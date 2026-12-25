const MONTH_NAMES = [
  'Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran',
  'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık',
]

export function monthName(year: number, month: number): string {
  return `${MONTH_NAMES[month - 1]} ${year}`
}

export function shortMonth(month: number): string {
  return MONTH_NAMES[month - 1].slice(0, 3)
}
