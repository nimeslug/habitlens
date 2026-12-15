import type { ReactNode } from 'react'
import type { Loadable } from './useApi.ts'

// Yükleniyor / hata durumlarını her sayfada aynı şekilde gösterir.
export function Show<T>({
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
