import { useSyncExternalStore } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import Portal from './Portal'
import './styles.css'
import { initTheme } from './theme'

initTheme()
if ('serviceWorker' in navigator && location.protocol !== 'file:') addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => {}))

const subscribe = f => { addEventListener('hashchange', f); return () => removeEventListener('hashchange', f) }
function Root() {
  const hash = useSyncExternalStore(subscribe, () => location.hash)
  const m = hash.match(/^#\/p\/([\w-]+)/)
  return m ? <Portal key={m[1]} token={m[1]} /> : <App />
}
createRoot(document.getElementById('root')).render(<Root />)
