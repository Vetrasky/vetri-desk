import { useCallback, useEffect, useState } from 'react'
import { api, CAT, URG } from './App'

const LBL = {
  login: 'Giriş yaptı', 'ticket.resolve': 'Ticket yanıtladı', 'ticket.close': 'Ticket kapattı', 'ticket.reopen': 'Ticket yeniden açtı', 'ticket.delete': 'Ticket sildi',
  'action.apply': 'Para işlemi uyguladı', 'order.add': 'Sipariş ekledi', 'order.import': 'CSV yükledi', 'order.sample': 'Örnek sipariş yükledi',
  'order.delete': 'Sipariş sildi', 'apikey.rotate': 'API anahtarını yeniledi', 'doc.add': 'Kural belgesi ekledi', 'doc.delete': 'Kural belgesi sildi',
  'team.add': 'Ekip üyesi ekledi', 'team.remove': 'Ekip üyesi sildi', 'customer.export': 'Müşteri verisini dışa aktardı', 'customer.delete': 'Müşteri verisini sildi',
  'ticket.assign': 'Ticket atadı', 'password.change': 'Şifresini değiştirdi', 'password.reset': 'Şifre sıfırladı', 'password.forgot': 'Şifre sıfırlama linki istedi', 'email.set': 'E-postasını güncelledi', 'settings.update': 'Ayarları değiştirdi', 'ticket.auto_assign': 'Ticket otomatik atandı', '2fa.enable': 'İki adımlı doğrulamayı açtı', '2fa.disable': 'İki adımlı doğrulamayı kapattı', '2fa.reset': 'İki adımlı doğrulamayı sıfırladı',
}
const ROLE = { admin: 'Yönetici', agent: 'Temsilci' }

function Team({ me, onError }) {
  const empty = { username: '', password: '', role: 'agent' }
  const [rows, setRows] = useState([])
  const [f, setF] = useState(empty)
  const load = useCallback(() => api('/team').then(setRows).catch(x => onError(x.message)), [onError])
  useEffect(() => { load() }, [load])
  const add = async e => {
    e.preventDefault()
    try { await api('/team', { json: f }); setF(empty); load() } catch (x) { onError(x.message) }
  }
  const remove = async m => {
    if (!confirm(`${m.username} silinsin mi? Oturumu hemen kapanır.`)) return
    try { await api('/team/' + m.id, { method: 'DELETE' }); load() } catch (x) { onError(x.message) }
  }
  const reset = async m => {
    const password = prompt(`${m.username} için yeni şifre (en az 8 karakter):`)
    if (!password) return
    try { await api(`/team/${m.id}/password`, { json: { password } }); alert('Şifre değişti, oturumları kapandı. Yeni şifreyi ona kendin ilet.') } catch (x) { onError(x.message) }
  }
  const reset2fa = async m => {
    if (!confirm(`${m.username} için iki adımlı doğrulama kapatılsın mı? Oturumu kapanır.`)) return
    try { await api(`/team/${m.id}/2fa/reset`, { method: 'POST' }); load() } catch (x) { onError(x.message) }
  }
  return (
    <section className="card">
      <h3>Ekip</h3>
      <p className="muted">Temsilci: ticket'ları görür, cevaplar, çözer. Sipariş, kurallar, para işlemi ve ayarlara erişemez. Yönetici: her şey.</p>
      {rows.map(m => (
        <div className="row between" key={m.id}>
          <span>{m.username} <b className="chip">{ROLE[m.role]}{m.owner ? ' · sahip' : ''}</b>{m.totp && <b className="chip">2FA</b>}</span>
          {!m.owner && m.username !== me.username && <span className="row"><button onClick={() => reset(m)}>Şifre sıfırla</button>{m.totp && <button onClick={() => reset2fa(m)}>2FA sıfırla</button>}<button className="danger" onClick={() => remove(m)}>Sil</button></span>}
        </div>
      ))}
      <form className="teamform" onSubmit={add}>
        <input placeholder="Kullanıcı adı" value={f.username} minLength={3} required onChange={e => setF({ ...f, username: e.target.value })} />
        <input placeholder="Şifre (en az 8)" type="password" value={f.password} minLength={8} required onChange={e => setF({ ...f, password: e.target.value })} />
        <select value={f.role} onChange={e => setF({ ...f, role: e.target.value })}>
          <option value="agent">Temsilci</option><option value="admin">Yönetici</option>
        </select>
        <button className="primary">Ekle</button>
      </form>
    </section>
  )
}

function Settings({ onError }) {
  const [s, setS] = useState(null)
  const [team, setTeam] = useState([])
  const [msg, setMsg] = useState('')
  useEffect(() => { Promise.all([api('/settings'), api('/team')]).then(([a, b]) => { setS(a); setTeam(b) }).catch(x => onError(x.message)) }, [onError])
  if (!s) return null
  const save = async e => {
    e.preventDefault(); setMsg('')
    try {
      const sla = Object.fromEntries(Object.entries(s.sla).map(([k, v]) => [k, Number(v)]))
      setS(await api('/settings', { method: 'PUT', json: { sla, routes: s.routes, balance: s.balance } })); setMsg('Kaydedildi. Açık ticket\'ların süresi yeni değerlere göre güncellendi.')
    } catch (x) { onError(x.message) }
  }
  return (
    <section className="card">
      <h3>SLA ve otomatik atama</h3>
      <p className="muted">Her aciliyet için cevap süresi (saat). Süre dolunca ticket "SLA aşıldı" sayılır.</p>
      <form className="acctform" onSubmit={save}>
        {Object.keys(URG).map(k => (
          <label className="row between" key={k}>{URG[k]}
            <input type="number" min="1" max="720" value={s.sla[k]} required onChange={e => setS({ ...s, sla: { ...s.sla, [k]: e.target.value } })} />
          </label>
        ))}
        <p className="muted">Yeni ticket hangi kategoride kime atansın?</p>
        {Object.keys(CAT).map(k => (
          <label className="row between" key={k}>{CAT[k]}
            <select value={s.routes[k] ?? ''} onChange={e => setS({ ...s, routes: { ...s.routes, [k]: e.target.value ? Number(e.target.value) : null } })}>
              <option value="">Otomatik atama yok</option>
              {team.map(m => <option key={m.id} value={m.id}>{m.username}</option>)}
            </select>
          </label>
        ))}
        <label className="row"><input type="checkbox" checked={s.balance} onChange={e => setS({ ...s, balance: e.target.checked })} /> Yönlendirmesi olmayanları en az açık işi olan temsilciye ver</label>
        <button className="primary">Kaydet</button>
      </form>
      {msg && <p className="flash" role="status">{msg}</p>}
    </section>
  )
}

function Customer({ onError }) {
  const [email, setEmail] = useState('')
  const [msg, setMsg] = useState('')
  const q = '?email=' + encodeURIComponent(email.trim())
  const download = async () => {
    try {
      const d = await api('/customers/export' + q)
      const a = document.createElement('a')
      a.href = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: 'application/json' }))
      a.download = `musteri-${email.trim()}.json`
      a.click(); URL.revokeObjectURL(a.href)
      setMsg(`${d.orders.length} sipariş, ${d.tickets.length} ticket, ${d.chats.length} sohbet indirildi.`)
    } catch (x) { onError(x.message) }
  }
  const wipe = async () => {
    if (!confirm(`${email.trim()} adresine ait tüm sipariş, sohbet ve ticket'lar kalıcı silinsin mi? Geri alınamaz.`)) return
    try {
      const d = await api('/customers' + q, { method: 'DELETE' })
      setMsg(`Silindi: ${d.orders} sipariş, ${d.tickets} ticket, ${d.chats} sohbet (${d.messages} mesaj).`)
    } catch (x) { onError(x.message) }
  }
  return (
    <section className="card">
      <h3>Müşteri verisi (KVKK)</h3>
      <p className="muted">Müşteri verisinin kopyasını isterse indir, silinmesini isterse sil. İşlem denetim kaydına yazılır.</p>
      <div className="row">
        <input type="email" placeholder="Müşteri e-postası" value={email} onChange={e => setEmail(e.target.value)} />
        <button disabled={!email.trim()} onClick={download}>Verisini indir</button>
        <button className="danger" disabled={!email.trim()} onClick={wipe}>Verisini sil</button>
      </div>
      {msg && <p className="flash" role="status">{msg}</p>}
    </section>
  )
}

function Audit({ onError }) {
  const [rows, setRows] = useState([])
  const load = useCallback(() => api('/audit').then(setRows).catch(x => onError(x.message)), [onError])
  useEffect(() => { load() }, [load])
  return (
    <section className="card">
      <div className="row between"><h3>Denetim kaydı <small className="muted">(son 200 işlem)</small></h3><button onClick={load}>Yenile</button></div>
      {rows.length === 0 && <p className="muted">Kayıt yok.</p>}
      <div className="audit">
        {rows.map((r, i) => (
          <p key={i}><span className="muted">{new Date(r.ts * 1000).toLocaleString('tr-TR')}</span> <b>{r.actor}</b> {LBL[r.action] || r.action}{r.detail && <small className="muted"> · {r.detail}</small>}</p>
        ))}
      </div>
    </section>
  )
}

export default function Admin({ me, onError }) {
  return (
    <div className="docs">
      <Team me={me} onError={onError} />
      <Settings onError={onError} />
      <Customer onError={onError} />
      <Audit onError={onError} />
    </div>
  )
}
