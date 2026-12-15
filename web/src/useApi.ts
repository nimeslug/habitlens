import { useEffect, useState } from 'react'

// Bir API isteğinin üç olası durumu; TypeScript her durumun ele alındığını kontrol eder.
export type Loadable<T> =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; data: T }

// İsteği bileşen açıldığında ve load değiştiğinde yapar (ör. başka bir ay seçilince).
// Sonuç, hangi load için geldiyse onunla birlikte saklanır: load değiştiyse yeni cevap
// gelene kadar durum "loading" olur. Böylece eski ayın verisi yeni ayın başlığı altında
// görünmez. load her çizimde yeniden oluşmasın diye çağıran taraf useCallback kullanmalı.
export function useApi<T>(load: () => Promise<T>): Loadable<T> {
  const [result, setResult] = useState<{ load: () => Promise<T>; state: Loadable<T> }>()

  useEffect(() => {
    let current = true // cevap gelmeden sayfa değişirse eski cevabı yok say
    load()
      .then((data) => current && setResult({ load, state: { status: 'ready', data } }))
      .catch(
        (error: Error) =>
          current && setResult({ load, state: { status: 'error', message: error.message } }),
      )
    return () => {
      current = false
    }
  }, [load])

  return result?.load === load ? result.state : { status: 'loading' }
}
