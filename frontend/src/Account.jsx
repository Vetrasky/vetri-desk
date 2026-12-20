import { useState } from 'react'
import { api } from './App'

export default function Account({ me, onError }) {
  const [f, setF] = useState({ old: '', new: '', again: '' })
  const [msg, setMsg] = useState('')
  const submit = async e => {
    e.preventDefault()
    setMsg('')
    if (f.new !== f.again) return onError('Yeni şifreler aynı değil.')
    try {
      await api('/password', { json: { old: f.old, new: f.new } })
      setF({ old: '', new: '', again: '' }); setMsg('Şifre değişti. Diğer cihazlardaki oturumların kapandı.')
    } catch (x) { onError(x.message) }
  }
  return (
    <div className="docs">
      <section className="card">
        <h3>Hesabım</h3>
        <p className="muted">{me.username} · {me.role === 'admin' ? 'Yönetici' : 'Temsilci'} · {me.business}</p>
        <form className="acctform" onSubmit={submit}>
          <input type="password" placeholder="Mevcut şifre" value={f.old} required autoComplete="current-password" onChange={e => setF({ ...f, old: e.target.value })} />
          <input type="password" placeholder="Yeni şifre (en az 8)" value={f.new} minLength={8} required autoComplete="new-password" onChange={e => setF({ ...f, new: e.target.value })} />
          <input type="password" placeholder="Yeni şifre tekrar" value={f.again} minLength={8} required autoComplete="new-password" onChange={e => setF({ ...f, again: e.target.value })} />
          <button className="primary">Şifreyi değiştir</button>
        </form>
        {msg && <p className="flash" role="status">{msg}</p>}
      </section>
    </div>
  )
}
