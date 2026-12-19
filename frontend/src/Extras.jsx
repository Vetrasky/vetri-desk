import { useCallback, useEffect, useRef, useState } from 'react'
import { api, CAT, URG } from './App'
import Integration from './Integration'

const ACT = { iade: 'Para iadesi', hediye_ceki: 'Hediye çeki' }

export function Action({ t, reload, onError, admin }) {
  const a = t.action
  if (!a) return null
  const apply = async () => {
    if (!confirm(`${a.order} için ${a.amount} TL ${ACT[a.type].toLowerCase()} uygulansın mı?`)) return
    try { await api(`/tickets/${t.id}/action`, { method: 'POST' }); reload() } catch (x) { onError(x.message) }
  }
  return (
    <div className="action">
      <span><b>{ACT[a.type]}</b> · {a.order} · {a.amount} TL</span>
      {a.applied ? <em>Uygulandı</em>
        : t.status === 'acik' ? (admin ? <button className="primary" onClick={apply}>Onayla ve uygula</button> : <em>Para işlemi için yönetici onayı gerekir</em>)
        : <em>Uygulanmadı</em>}
    </div>
  )
}

export function Orders({ onError, me }) {
  const empty = { no: '', customer: '', email: '', product: '', status: '', amount: '' }
  const [rows, setRows] = useState(null)
  const [f, setF] = useState(empty)
  const [flash, setFlash] = useState('')
  const load = useCallback(() => api('/orders').then(setRows).catch(x => onError(x.message)), [onError])
  useEffect(() => { load() }, [load])
  const act = async (path, opt) => { try { await api(path, opt); load(); return true } catch (x) { onError(x.message) } }
  const add = async e => {
    e.preventDefault()
    try {
      const r = await api('/orders', { json: { ...f, amount: Number(f.amount) } })
      setF(empty); setFlash('Sipariş eklendi. Sipariş no: ' + r.no); load()
    } catch (x) { onError(x.message) }
  }
  const field = (k, label, props = {}) => <input placeholder={label} value={f[k]} required onChange={e => setF({ ...f, [k]: e.target.value })} {...props} />
  if (!rows) return null
  return (
    <div className="docs">
      <p className="muted">Siparişler normalde mağazadan otomatik gelir (aşağıdaki entegrasyon). Müşteri sipariş numarası ve e-postasıyla giriş yapar; V.E.T.R.I. yalnızca onun siparişlerine bakar. Elle eklersen sipariş no boş bırakılınca rastgele üretilir.</p>
      <Integration me={me} onImported={load} onError={onError} />
      <form className="card orderform" onSubmit={add}>
        {field('no', 'Sipariş no (otomatik)', { minLength: 2, required: false })}{field('customer', 'Müşteri')}{field('email', 'E-posta', { type: 'email' })}{field('product', 'Ürün')}{field('status', 'Durum')}
        {field('amount', 'Tutar (TL)', { type: 'number', min: 1, step: 1 })}
        <button className="primary">Ekle</button>
      </form>
      {flash && <p className="flash" role="status">{flash}</p>}
      {rows.length === 0 && <div className="empty">Henüz sipariş yok.<br /><button onClick={() => act('/orders/sample', { method: 'POST' })}>Örnek siparişleri yükle</button></div>}
      {rows.map(o => (
        <div className="card order" key={o.id}>
          <b>{o.no}</b><span>{o.customer}<br /><small className="muted">{o.email || 'e-posta yok'}</small></span><span>{o.product}</span><span>{o.status}</span><span>{o.amount} TL</span>
          <span className="muted">{[o.refunded > 0 && `İade: ${o.refunded} TL`, o.voucher > 0 && `Çek: ${o.voucher} TL`].filter(Boolean).join(' · ')}</span>
          <button className="danger" onClick={() => confirm('Sipariş silinsin mi?') && act('/orders/' + o.id, { method: 'DELETE' })}>Sil</button>
        </div>
      ))}
    </div>
  )
}

export function Accuracy() {
  const [results, setResults] = useState([])
  const [status, setStatus] = useState('')
  const [running, setRunning] = useState(false)
  const run = useRef(0)
  useEffect(() => () => { run.current++ }, [])
  const start = async () => {
    const id = ++run.current
    setResults([]); setRunning(true)
    for (let i = 0, fails = 0; i < 100 && run.current === id;) {
      setStatus(`${i}/100 mesaj (ücretsiz planda 10-20 dk sürebilir)`)
      try {
        const r = await api('/eval/' + i, { method: 'POST' })
        if (run.current !== id) return
        setResults(v => [...v, r]); i++; fails = 0
      } catch (x) {
        if (++fails > 8) { setStatus(x.message); setRunning(false); return }
        setStatus(`${x.message} 30 sn sonra devam…`)
        await new Promise(ok => setTimeout(ok, 30000))
      }
    }
    if (run.current === id) { setStatus('Tamamlandı'); setRunning(false) }
  }
  const stop = () => { run.current++; setRunning(false); setStatus('Durduruldu') }
  const pct = k => results.length ? Math.round(results.filter(r => r.got[k] === r.expected[k]).length / results.length * 100) : 0
  const wrong = results.filter(r => r.got.category !== r.expected.category || r.got.urgency !== r.expected.urgency)
  return (
    <div className="card">
      <div className="row between"><h3>Doğruluk testi</h3>{running ? <button onClick={stop}>Durdur</button> : <button onClick={start}>100 mesajla test et</button>}</div>
      {status && <p className="muted">{status}</p>}
      {results.length > 0 && <>
        <div className="kpis two">
          <div className="kpi"><b>%{pct('category')}</b><span>Kategori doğruluğu</span></div>
          <div className="kpi"><b>%{pct('urgency')}</b><span>Aciliyet doğruluğu</span></div>
        </div>
        {wrong.length > 0 && <details><summary>Farklı bulunanlar ({wrong.length})</summary>
          {wrong.map(r => <pre key={r.message}>{r.message}{'\n'}Beklenen: {CAT[r.expected.category]} / {URG[r.expected.urgency]} · Model: {CAT[r.got.category]} / {URG[r.got.urgency]}</pre>)}
        </details>}
      </>}
    </div>
  )
}

function beep() {
  try {
    const ctx = new AudioContext()
    for (const [at, hz] of [[0, 880], [0.22, 1175]]) {
      const o = ctx.createOscillator(), g = ctx.createGain()
      o.frequency.value = hz
      g.gain.setValueAtTime(0.15, ctx.currentTime + at)
      g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + at + 0.2)
      o.connect(g).connect(ctx.destination)
      o.start(ctx.currentTime + at); o.stop(ctx.currentTime + at + 0.2)
    }
    setTimeout(() => ctx.close(), 800)
  } catch { /* ses yoksa görsel uyarı yeterli */ }
}

/** İlk yüklemeden sonra ortaya çıkan açık kritik ticket'ı döndürür. */
export function useCriticalAlert(tickets, loaded) {
  const known = useRef(null)
  const [alert, setAlert] = useState(null)
  useEffect(() => {
    if (!loaded) return
    const crit = tickets.filter(t => t.status === 'acik' && t.urgency === 'kritik')
    const fresh = known.current && crit.find(t => !known.current.has(t.id))
    known.current = new Set([...(known.current || []), ...crit.map(t => t.id)])
    if (fresh) { setAlert(fresh); beep() }
  }, [tickets, loaded])
  return [alert, () => setAlert(null)]
}
