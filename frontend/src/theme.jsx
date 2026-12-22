import { useState } from 'react'

const KEY = 'vetri-theme'
const COLORS = { dark: '#060d14', light: '#f3f7fa' }
const read = () => { try { return localStorage.getItem(KEY) } catch { return null } }
const system = () => (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark')

export function applyTheme(t) {
  document.documentElement.dataset.theme = t
  document.querySelector('meta[name=theme-color]')?.setAttribute('content', COLORS[t])
}
export const initTheme = () => applyTheme(read() === 'light' || read() === 'dark' ? read() : system())

export function ThemeToggle() {
  const [t, setT] = useState(() => document.documentElement.dataset.theme || 'dark')
  const flip = () => {
    const n = t === 'dark' ? 'light' : 'dark'
    try { localStorage.setItem(KEY, n) } catch { /* depolama kapalı: yalnızca bu oturum */ }
    applyTheme(n); setT(n)
  }
  return <button className="theme" onClick={flip} aria-label={t === 'dark' ? 'Açık temaya geç' : 'Koyu temaya geç'} title={t === 'dark' ? 'Açık tema' : 'Koyu tema'}>{t === 'dark' ? '☀' : '☾'}</button>
}
