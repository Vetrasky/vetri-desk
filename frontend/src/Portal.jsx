import { useCallback, useEffect, useRef, useState } from 'react'
import { Bot } from './App'
import { ThemeToggle } from './theme'

const store = {
  get: k => { try { return localStorage.getItem(k) } catch { return null } },
  set: (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v) } catch { /* depolama kapalıysa sohbet yine çalışır */ } },
}
const WHO = { customer: 'Sen', bot: 'V.E.T.R.I.', agent: 'Destek ekibi' }
const HINTS = ['İade süresi kaç gün?', 'Kargom ne zaman gelir?', 'Bir insanla konuşmak istiyorum']

async function call(path, { json, token } = {}) {
  const headers = {}
  if (json) headers['Content-Type'] = 'application/json'
  if (token) headers['X-Customer'] = token
  const r = await fetch('/api' + path, { method: json ? 'POST' : 'GET', headers, body: json && JSON.stringify(json) })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw Object.assign(new Error(typeof data.detail === 'string' ? data.detail : 'Mesajını kontrol et.'), { status: r.status })
  return data
}

function Account({ portal, info, token, chats, current, onToken, onOpen, onLogout }) {
  const [f, setF] = useState({ order_no: '', email: '', code: '' })
  const [step, setStep] = useState('email')
  const [err, setErr] = useState('')
  const submit = async e => {
    e.preventDefault()
    try { onToken((await call(`/c/${portal}/login`, { json: f })).token); setErr('') } catch (x) { setErr(x.message) }
  }
  if (info.customer) {
    return (
      <div className="acct">
        <div className="row between">
          <span>Merhaba <b>{info.customer.name}</b></span>
          <button className="link" onClick={async () => { await call(`/c/${portal}/logout`, { json: {}, token }).catch(() => {}); onLogout() }}>Çıkış yap</button>
        </div>
        <div className="orders">
          {info.orders.map(o => (
            <button key={o.no} onClick={() => onToken(token, `${o.no} numaralı siparişim hakkında: `)}>
              <b>{o.no}</b> {o.product}<small>{o.status}{o.refunded > 0 && ` · ${o.refunded} TL iade edildi`}</small>
            </button>
          ))}
        </div>
        {chats.length > 0 && (
          <details className="mine">
            <summary>Taleplerim ({chats.length})</summary>
            <ul>
              {chats.map(c => (
                <li key={c.key}>
                  <button className={c.key === current ? 'on' : ''} onClick={() => onOpen(c.key)}>
                    <span>{c.title}</span>
                    <small>{c.state === 'human' ? 'Destek ekibinde' : 'Yanıtlandı'} · {new Date(c.updated * 1000).toLocaleDateString('tr-TR')}</small>
                  </button>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    )
  }
  const sendCode = async e => {
    e.preventDefault()
    try { await call(`/c/${portal}/otp`, { json: { email: f.email } }); setStep('code'); setErr('') } catch (x) { setErr(x.message) }
  }
  const verify = async e => {
    e.preventDefault()
    try { onToken((await call(`/c/${portal}/otp/verify`, { json: { email: f.email, code: f.code } })).token); setErr('') } catch (x) { setErr(x.message) }
  }
  const orderForm = (
    <form onSubmit={submit}>
      <input placeholder="Sipariş numarası" value={f.order_no} minLength={2} required onChange={e => setF({ ...f, order_no: e.target.value })} />
      <input placeholder="Sipariş e-postası" type="email" value={f.email} required onChange={e => setF({ ...f, email: e.target.value })} />
      {err && !info.otp && <p className="err">{err}</p>}
      <button className="primary">Giriş yap</button>
    </form>
  )
  return (
    <details className="acct">
      <summary>Siparişim için giriş yap (taleplerini her cihazdan görürsün)</summary>
      {info.otp ? (
        <>
          {step === 'email'
            ? <form onSubmit={sendCode}>
                <input placeholder="Sipariş e-postası" type="email" value={f.email} required onChange={e => setF({ ...f, email: e.target.value })} />
                {err && <p className="err">{err}</p>}
                <button className="primary">E-postama kod gönder</button>
              </form>
            : <form onSubmit={verify}>
                <p className="muted">Kayıtlı bir adres girdiysen {f.email} adresine 6 haneli kod gönderdik (10 dakika geçerli).</p>
                <input placeholder="6 haneli kod" inputMode="numeric" pattern="\d{6}" maxLength={6} value={f.code} required autoComplete="one-time-code" onChange={e => setF({ ...f, code: e.target.value })} />
                {err && <p className="err">{err}</p>}
                <button className="primary">Giriş yap</button>
                <button type="button" className="link" onClick={() => { setStep('email'); setErr('') }}>Başka adres</button>
              </form>}
          {!info.otp_only && <details className="alt"><summary>Sipariş numarasıyla giriş</summary>{orderForm}</details>}
        </>
      ) : orderForm}
    </details>
  )
}

export default function Portal({ token: portal }) {
  const ck = 'vetri_cust_' + portal, kk = 'vetri_chat_' + portal
  const [info, setInfo] = useState(null)
  const [fatal, setFatal] = useState('')
  const [err, setErr] = useState('')
  const [cust, setCust] = useState(() => store.get(ck))
  const [key, setKey] = useState(() => store.get(kk))
  const [msgs, setMsgs] = useState([])
  const [state, setState] = useState('bot')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [chats, setChats] = useState([])
  const [rate, setRate] = useState(false)
  const end = useRef(null)

  const loadInfo = useCallback(() => call(`/c/${portal}/me`, { token: cust }).then(d => {
    setInfo(d)
    if (cust && !d.customer) { setCust(null); store.set(ck, null) }
  }).catch(x => setFatal(x.message)), [portal, cust, ck])
  useEffect(() => { loadInfo() }, [loadInfo])

  useEffect(() => {
    if (!key) return
    const load = () => call(`/c/${portal}/chat/${key}`, { token: cust }).then(d => { setMsgs(d.messages); setState(d.state); setRate(!!d.rate) })
      .catch(x => { if (x.status === 404) { setKey(null); store.set(kk, null); setMsgs([]) } })
    load()
    const id = setInterval(load, 4000)
    return () => clearInterval(id)
  }, [key, portal, kk, cust])
  useEffect(() => {
    if (!cust) { setChats([]); return }
    call(`/c/${portal}/chats`, { token: cust }).then(setChats).catch(() => {})
  }, [portal, cust, key, msgs.length, state])
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [msgs, busy])

  const setToken = (t, prefill) => {
    setCust(t); store.set(ck, t)
    if (prefill) setText(prefill)
  }
  const send = async e => {
    e?.preventDefault()
    const m = text.trim()
    if (!m || busy) return
    setBusy(true); setErr(''); setText('')
    setMsgs(v => [...v, { role: 'customer', text: m, created: Date.now() / 1000 }])
    try {
      const d = await call(`/c/${portal}/chat`, { json: { key, message: m }, token: cust })
      setKey(d.key); store.set(kk, d.key); setMsgs(d.messages); setState(d.state); setRate(!!d.rate)
    } catch (x) { setErr(x.message); setText(m); setMsgs(v => v.slice(0, -1)) }
    setBusy(false)
  }
  const score = async n => {
    try { await call(`/c/${portal}/chat/${key}/rate`, { json: { score: n }, token: cust }); setRate(false) } catch (x) { setErr(x.message) }
  }
  const open = k => { setMsgs([]); setState('bot'); setRate(false); setKey(k); store.set(kk, k) }
  const fresh = () => { setKey(null); store.set(kk, null); setMsgs([]); setState('bot'); setRate(false) }

  if (fatal) return <div className="hub"><p className="err">{fatal}</p></div>
  if (!info) return null
  return (
    <div className="hub">
      <header className="hubhead">
        <Bot size={40} />
        <div><b>{info.business}</b><span>V.E.T.R.I. destek asistanı</span></div>
        {msgs.length > 0 && <button className="link" onClick={fresh}>Yeni sohbet</button>}
        <ThemeToggle />
      </header>
      <Account portal={portal} info={info} token={cust} chats={chats} current={key} onOpen={open} onToken={setToken} onLogout={() => { setToken(null); fresh() }} />
      <div className="msgs" aria-live="polite">
        {msgs.length === 0 && (
          <div className="hello">
            <p>Merhaba, ben V.E.T.R.I. Sorunu yaz; cevap bulamazsam destek ekibine iletirim.</p>
            {HINTS.map(h => <button key={h} onClick={() => setText(h)}>{h}</button>)}
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={'msg ' + m.role}><small>{WHO[m.role]}</small><p>{m.text}</p></div>
        ))}
        {busy && <div className="msg bot"><small>V.E.T.R.I.</small><p>Yazıyor…</p></div>}
        {rate && (
          <div className="rate"><span>Destek nasıl geçti?</span>
            {[1, 2, 3, 4, 5].map(n => <button key={n} aria-label={`${n} puan`} onClick={() => score(n)}>{'★'.repeat(n)}</button>)}
          </div>
        )}
        {state === 'human' && <p className="banner">Talebin destek ekibinde. Cevap gelince burada görünecek; bu sohbeti sonra aynı cihazdan açabilirsin.</p>}
        <div ref={end} />
      </div>
      {err && <p className="err">{err}</p>}
      <form className="compose" onSubmit={send}>
        <input value={text} onChange={e => setText(e.target.value)} placeholder="Mesajını yaz" maxLength={2000} aria-label="Mesaj" />
        <button className="primary" disabled={busy || !text.trim()}>Gönder</button>
      </form>
    </div>
  )
}
