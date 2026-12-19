import { useEffect, useState } from 'react'
import { api } from './App'

const WHO = { customer: 'Müşteri', bot: 'V.E.T.R.I.', agent: 'Destek ekibi' }

export function Customer({ t }) {
  return (
    <div className="cust">
      <b>{t.customer || 'Müşteri'}</b>
      <span className="muted">{t.email || 'sipariş girişi yapmadı'}</span>
      <em className={t.email ? 'ok' : 'warn'}>{t.email ? 'Doğrulanmış' : 'Doğrulanmamış'}</em>
    </div>
  )
}

export function Transcript({ t }) {
  const [msgs, setMsgs] = useState([])
  useEffect(() => { api(`/tickets/${t.id}/chat`).then(setMsgs).catch(() => {}) }, [t.id, t.message, t.status])
  if (!msgs.length) return null
  return (
    <details>
      <summary>Sohbet geçmişi ({msgs.length})</summary>
      <div className="tx">{msgs.map((m, i) => <p key={i} className={m.role}><b>{WHO[m.role]}</b> {m.text}</p>)}</div>
    </details>
  )
}
