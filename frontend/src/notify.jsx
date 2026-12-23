import { useEffect, useState } from 'react'
import { api } from './App'

const KEY = 'vetri-notify'
const supported = () => 'Notification' in window
const wanted = () => { try { return localStorage.getItem(KEY) === '1' } catch { return false } }

async function show(title, body) {
  const options = { body, icon: '/icon-192.png', tag: title }
  const reg = await navigator.serviceWorker?.getRegistration()
  if (reg) return reg.showNotification(title, options)  // Android yalnızca bu yolu kabul eder
  new Notification(title, options)
}

// Panel açıkken (arka planda da) üzerime atanan ticket'ı ve müşterinin yeni yanıtını bildirir.
export default function useNotifications(me) {
  useEffect(() => {
    if (!me || me.must_2fa || !supported()) return
    let known = null
    const check = async () => {
      if (!wanted() || Notification.permission !== 'granted') { known = null; return }
      const rows = await api('/tickets?mine=true&status=acik&limit=500').catch(() => null)
      if (!rows) return
      for (const t of rows) {
        if (!known) break
        if (!known.has(t.id)) show(`Sana ticket atandı: #${t.id}`, t.title).catch(() => {})
        else if (t.last_from === 'customer' && t.last_ts !== known.get(t.id)) show(`Müşteriden yeni yanıt: #${t.id}`, t.title).catch(() => {})
      }
      known = new Map(rows.map(t => [t.id, t.last_ts]))
    }
    check()
    const id = setInterval(check, 10000)
    return () => clearInterval(id)
  }, [me])
}

export function BrowserNotify() {
  const [on, setOn] = useState(() => supported() && wanted() && Notification.permission === 'granted')
  const [blocked, setBlocked] = useState(() => supported() && Notification.permission === 'denied')
  if (!supported()) return <p className="muted">Bu tarayıcı bildirim desteklemiyor.</p>
  const toggle = async e => {
    const want = e.target.checked
    const ok = want && (await Notification.requestPermission()) === 'granted'
    setBlocked(want && !ok)
    try { localStorage.setItem(KEY, ok ? '1' : '0') } catch { /* depolama kapalı */ }
    setOn(ok)
  }
  return (
    <>
      <label className="row"><input type="checkbox" checked={on} onChange={toggle} /> Bu cihazda tarayıcı bildirimi göster (panel açıkken)</label>
      {blocked && <p className="warn">Tarayıcı bildirime izin vermedi; site ayarlarından açabilirsin.</p>}
    </>
  )
}
