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

const SENDER = { customer: 'Müşteri', agent: 'Destek ekibi' }

export function Thread({ t }) {
  const [msgs, setMsgs] = useState([])
  const [files, setFiles] = useState([])
  useEffect(() => {
    api(`/tickets/${t.id}/thread`).then(setMsgs).catch(() => {})
    api(`/tickets/${t.id}/files`).then(setFiles).catch(() => {})
  }, [t])
  return (
    <>
      {(msgs.length > 1 || (msgs.length === 1 && t.status === 'acik')) && <>
        <h3>Yazışma</h3>
        <div className="tx thread">{msgs.map((m, i) => <p key={i} className={m.sender}><b>{m.author || SENDER[m.sender]}</b> <small className="muted">{new Date(m.ts * 1000).toLocaleString('tr-TR')}</small><br />{m.text}</p>)}</div>
      </>}
      {files.length > 0 && <>
        <h3>Ekler</h3>
        <div className="files">
          {files.map(f => f.mime.startsWith('image/')
            ? <a key={f.id} href={`/api/files/${f.id}`} target="_blank" rel="noopener" title={f.name}><img src={`/api/files/${f.id}`} alt={f.name} /></a>
            : <a key={f.id} className="btn" href={`/api/files/${f.id}`} download>📎 {f.name}</a>)}
        </div>
      </>}
    </>
  )
}
