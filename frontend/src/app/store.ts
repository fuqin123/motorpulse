/* UI 偏好（localStorage 持久化） */
import { create } from 'zustand'

interface UiState {
  compact: boolean
  toggleCompact: () => void
}

export const useUi = create<UiState>((set) => ({
  compact: localStorage.getItem('mp-compact') === '1',
  toggleCompact: () =>
    set((s) => {
      const next = !s.compact
      localStorage.setItem('mp-compact', next ? '1' : '0')
      return { compact: next }
    }),
}))

export function useIsMobile() {
  // 布局断点：900px（ARCHITECTURE 12.1）
  return typeof window !== 'undefined' ? window.innerWidth <= 900 : false
}
