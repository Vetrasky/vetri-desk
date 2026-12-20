import { useCallback, useEffect, useState } from 'react'
import { api } from './App'

export function Assign({ t, me, reload, onError }) {
  const [team, setTeam] = useState([])
  const admin = me.role === 'admin'
  useEffect(() => { if (admin) api('/team').then(setTeam).catch(() => {}) }, [admin])
  const set = async user_id => {
    try { await api(`/tickets/${t.id}/assign`, { json: { user_id } }); reload() } catch (x) { onError(x.message) }
  }
  const mine = t.assignee === me.id
  return (
    <div className="row assign">
      <span className="muted">Sorumlu:</span>
      {admin
        ? <select value={t.assignee ?? ''} onChange={e => set(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Atanmamış</option>
            {team.map(m => <option key={m.id} value={m.id}>{m.username}</option>)}
          </select>
        : <>
            <b>{t.assignee_name || 'Atanmamış'}</b>
            {(!t.assignee || mine) && <button onClick={() => set(mine ? null : me.id)}>{mine ? 'Bırak' : 'Üstüme al'}</button>}
          </>}
    </div>
  )
}

export function Notes({ t, onError }) {
  const [rows, setRows] = useState([])
  const [text, setText] = useState('')
  const load = useCallback(() => api(`/tickets/${t.id}/notes`).then(setRows).catch(x => onError(x.message)), [t.id, onError])
  useEffect(() => { load() }, [load])
  const add = async e => {
    e.preventDefault()
    try { setRows(await api(`/tickets/${t.id}/notes`, { json: { text } })); setText('') } catch (x) { onError(x.message) }
  }
  return (
    <details className="notes" open>
      <summary>İç notlar ({rows.length}) <small className="muted">müşteri görmez</small></summary>
      {rows.map((n, i) => (
        <p key={i}><b>{n.author}</b> <small className="muted">{new Date(n.ts * 1000).toLocaleString('tr-TR')}</small><br />{n.text}</p>
      ))}
      <form className="row" onSubmit={add}>
        <input value={text} onChange={e => setText(e.target.value)} placeholder="Ekip için not yaz" maxLength={2000} required />
        <button>Ekle</button>
      </form>
    </details>
  )
}
