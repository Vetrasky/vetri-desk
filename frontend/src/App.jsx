import { useCallback, useEffect, useRef, useState } from 'react'
import { Accuracy, Action, Orders, useCriticalAlert } from './Extras'
import { Customer, Thread, Transcript } from './TicketChat'
import Performance from './Performance'
import Tags from './Tags'
import useNotifications from './notify'
import Admin from './Admin'
import Account from './Account'
import { Assign, Notes } from './Triage'
import { ThemeToggle } from './theme'

export const URG = { kritik: 'Kritik', yuksek: 'Yüksek', orta: 'Orta', dusuk: 'Düşük' }
export const CAT = { odeme: 'Ödeme', iade: 'İade', kargo: 'Kargo', teknik: 'Teknik', hesap: 'Hesap', sikayet: 'Şikâyet', diger: 'Diğer' }
const SEN = { ofkeli: 'Öfkeli', uzgun: 'Üzgün', notr: 'Nötr', memnun: 'Memnun' }

const PAGE = 100

export async function api(path, { json, file, method } = {}) {
  const opt = { method: method || (json || file ? 'POST' : 'GET') }
  if (json) { opt.body = JSON.stringify(json); opt.headers = { 'Content-Type': 'application/json' } }
  if (file) { opt.body = new FormData(); opt.body.append('file', file, file.name) }
  const r = await fetch('/api' + path, opt)
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw Object.assign(new Error(typeof data.detail === 'string' ? data.detail : 'Girdiğin bilgileri kontrol et.'), { data })
  if (r.headers.has('X-Total-Count')) data.total = Number(r.headers.get('X-Total-Count'))
  return data
}

export function useOrigin() {
  const [origin, setOrigin] = useState(location.origin)
  useEffect(() => { api('/config').then(c => c.public && setOrigin(c.public)).catch(() => {}) }, [])
  return origin
}

const SSO_MSG = { hata: 'Kurumsal girişte hata oluştu, tekrar dene.', iptal: 'Kurumsal giriş iptal edildi.', yok: 'Bu kurumsal hesap hiçbir kullanıcıya bağlı değil. Önce şifrenle giriş yapıp Hesabım sekmesinden bağla.', baska: 'Bu kurumsal hesap başka bir kullanıcıya bağlı.', bagli: 'Kurumsal hesap bağlandı.' }
const SSO_NOTICE = SSO_MSG[new URLSearchParams(location.search).get('sso')] || ''
if (location.search.includes('sso=')) history.replaceState(null, '', location.pathname + location.hash)

function Login({ onDone }) {
  const token = (location.hash.match(/^#\/reset\/([\w-]+)/) || [])[1]
  const [mode, setMode] = useState(token ? 'reset' : 'login')
  const [f, setF] = useState({ username: '', password: '', again: '', invite: '', code: '' })
  const [needCode, setNeedCode] = useState(false)
  const [err, setErr] = useState(SSO_NOTICE && SSO_NOTICE !== SSO_MSG.bagli ? SSO_NOTICE : '')
  const [info, setInfo] = useState('')
  const [cfg, setCfg] = useState({})
  useEffect(() => { api('/config').then(setCfg).catch(() => {}) }, [])
  const go = m => { setMode(m); setErr(''); setInfo('') }
  const submit = async e => {
    e.preventDefault()
    setErr(''); setInfo('')
    try {
      if (mode === 'forgot') {
        await api('/forgot', { json: { username: f.username } })
        return setInfo('Hesabına kayıtlı bir e-posta varsa sıfırlama linki gönderildi (30 dakika geçerli).')
      }
      if (mode === 'reset') {
        if (f.password !== f.again) return setErr('Yeni şifreler aynı değil.')
        await api('/reset', { json: { token, password: f.password, code: f.code } })
        history.replaceState(null, '', location.pathname)
        setF({ ...f, password: '', again: '', code: '' }); setNeedCode(false); go('login')
        return setInfo('Şifren değişti. Yeni şifrenle giriş yapabilirsin.')
      }
      await api('/' + mode, { json: f }); onDone()
    } catch (x) {
      if (x.data?.need_code) { setNeedCode(true); setErr('') } else setErr(x.message)
    }
  }
  const title = { login: 'Giriş yap', register: 'Kayıt ol', forgot: 'Link gönder', reset: 'Şifreyi değiştir' }[mode]
  return (
    <form className="login" onSubmit={submit}>
      <Bot size={96} />
      <h1>V.E.T.R.I. <span>Desk</span></h1>
      {mode !== 'reset' && <input placeholder="Kullanıcı adı" value={f.username} minLength={3} required onChange={e => setF({ ...f, username: e.target.value })} />}
      {(mode === 'login' || mode === 'register') && <input placeholder={mode === 'register' ? 'Şifre (en az 8 karakter)' : 'Şifre'} type="password" value={f.password} minLength={mode === 'register' ? 8 : 1} required onChange={e => setF({ ...f, password: e.target.value })} />}
      {mode === 'reset' && <>
        <input placeholder="Yeni şifre (en az 8 karakter)" type="password" value={f.password} minLength={8} required autoComplete="new-password" onChange={e => setF({ ...f, password: e.target.value })} />
        <input placeholder="Yeni şifre tekrar" type="password" value={f.again} minLength={8} required autoComplete="new-password" onChange={e => setF({ ...f, again: e.target.value })} />
      </>}
      {needCode && (mode === 'login' || mode === 'reset') && <input placeholder="Doğrulama kodu (6 hane) ya da kurtarma kodu" autoComplete="one-time-code" autoFocus value={f.code} required onChange={e => setF({ ...f, code: e.target.value })} />}
      {cfg.invite && mode === 'register' && <input placeholder="Davet kodu" value={f.invite} required onChange={e => setF({ ...f, invite: e.target.value })} />}
      {err && <p className="err">{err}</p>}
      {info && <p className="flash" role="status">{info}</p>}
      <button className="primary">{title}</button>
      {mode === 'login' && cfg.sso && <button type="button" onClick={() => { location.href = '/api/sso/start' }}>{cfg.sso} ile giriş</button>}
      {mode === 'login' && cfg.reset && <button type="button" className="link" onClick={() => go('forgot')}>Şifremi unuttum</button>}
      {mode === 'login' && <button type="button" className="link" onClick={() => go('register')}>Hesabın yok mu? Kayıt ol</button>}
      {mode !== 'login' && <button type="button" className="link" onClick={() => go('login')}>Giriş ekranına dön</button>}
    </form>
  )
}

export function Bot({ size = 64 }) {
  return (
    <svg className="bot" width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
      <line x1="50" y1="8" x2="50" y2="24" stroke="currentColor" strokeWidth="3" />
      <circle className="antenna" cx="50" cy="8" r="6" />
      <rect x="14" y="24" width="72" height="62" rx="24" fill="var(--panel)" stroke="currentColor" strokeWidth="3" />
      <g className="eyes"><rect x="32" y="44" width="11" height="20" rx="5.5" /><rect x="57" y="44" width="11" height="20" rx="5.5" /></g>
    </svg>
  )
}

function sla(t, now) {
  if (t.status !== 'acik') return [t.merged_into ? (t.merged_into > 0 ? `#${t.merged_into} ile birleştirildi` : 'Birleştirildi') : t.status === 'kapali' ? 'Kapatıldı' : 'Yanıtlandı', 'done']
  const s = t.due - now / 1000, a = Math.abs(s)
  const txt = a >= 3600 ? `${Math.floor(a / 3600)} sa ${Math.floor(a % 3600 / 60)} dk` : `${Math.floor(a / 60)} dk`
  return s < 0 ? [`${txt} gecikti`, 'late'] : [`${txt} kaldı`, '']
}

function Composer({ onCreated, onError }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState('')
  const rec = useRef(null)
  const [recording, setRecording] = useState(false)
  const add = t => setText(v => (v ? v + '\n' : '') + t)
  const media = async (kind, file) => {
    setBusy(kind === 'transcribe' ? 'Ses yazıya çevriliyor…' : 'Görsel okunuyor…')
    try { add((await api('/' + kind, { file })).text) } catch (x) { onError(x.message) }
    setBusy('')
  }
  const mic = async () => {
    if (recording) return rec.current.stop()
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const r = new MediaRecorder(stream), parts = []
      r.ondataavailable = e => parts.push(e.data)
      r.onstop = () => {
        stream.getTracks().forEach(t => t.stop())
        setRecording(false)
        const ext = r.mimeType.includes('mp4') ? 'mp4' : r.mimeType.includes('ogg') ? 'ogg' : 'webm'
        media('transcribe', new File(parts, 'kayit.' + ext, { type: r.mimeType }))
      }
      r.start(); rec.current = r; setRecording(true)
    } catch { onError('Mikrofona erişilemedi.') }
  }
  const send = async () => {
    setBusy('V.E.T.R.I. analiz ediyor…')
    try { const t = await api('/tickets', { json: { message: text } }); setText(''); onCreated(t) }
    catch (x) { onError(x.message) }
    setBusy('')
  }
  return (
    <div className="composer">
      <textarea value={text} onChange={e => setText(e.target.value)} placeholder="Müşteri mesajını yapıştır, söyle ya da ekran görüntüsü ekle" maxLength={8000} disabled={!!busy} />
      <div className="row">
        <button onClick={mic} disabled={!!busy} className={recording ? 'rec' : ''}>{recording ? 'Kaydı bitir' : 'Sesle gir'}</button>
        <label className="btn">Ses dosyası
          <input type="file" accept="audio/*" hidden disabled={!!busy || recording} onChange={e => { const f = e.target.files[0]; e.target.value = ''; f && media('transcribe', f) }} />
        </label>
        <label className="btn">Ekran görüntüsü
          <input type="file" accept="image/png,image/jpeg,image/webp" hidden disabled={!!busy || recording} onChange={e => { const f = e.target.files[0]; e.target.value = ''; f && media('image', f) }} />
        </label>
        <span className="busy">{busy}</span>
        <button className="primary" onClick={send} disabled={!!busy || recording || text.trim().length < 3}>Analiz et</button>
      </div>
    </div>
  )
}

function Detail({ t, now, reload, onError, admin, me, onSelect }) {
  const [reply, setReply] = useState(t.reply || t.draft)
  const [byMail, setByMail] = useState(false)
  const [canned, setCanned] = useState([])
  const [hist, setHist] = useState([])
  const [into, setInto] = useState('')
  useEffect(() => { api(`/tickets/${t.id}/history`).then(setHist).catch(() => {}) }, [t.id])
  const [targets, setTargets] = useState([])
  useEffect(() => { t.status === 'acik' && api('/tickets?status=acik&limit=100' + (t.email ? `&email=${encodeURIComponent(t.email)}` : '')).then(setTargets).catch(() => {}) }, [t.id, t.status, t.email])
  const mergeTargets = targets.filter(x => x.id !== t.id)
  const merge = async () => { try { await api(`/tickets/${t.id}/merge`, { json: { into: Number(into) } }); onSelect(Number(into)); reload() } catch (x) { onError(x.message) } }
  useEffect(() => { t.status === 'acik' && api('/canned').then(setCanned).catch(() => {}) }, [t.status])
  const act = async (path, opt) => { try { await api(`/tickets/${t.id}${path}`, opt); reload() } catch (x) { onError(x.message) } }
  const [time, cls] = sla(t, now)
  return (
    <div className="detail">
      <div className="chips">
        <b className={'chip u-' + t.urgency}>{URG[t.urgency]}</b>
        <b className="chip">{CAT[t.category]}</b>
        <b className="chip">{SEN[t.sentiment]}</b>
        <b className={'chip ' + cls}>{time}</b>
      </div>
      <h2>#{t.id} {t.title}</h2>
      <p className="muted">{t.summary}</p>
      {t.status === 'acik' && t.missing.length > 0 && <p className="warn">Eksik bilgi: {t.missing.join(', ')}</p>}
      {t.rating && <p className="muted">Müşteri puanı: <b>{'★'.repeat(t.rating)}{'☆'.repeat(5 - t.rating)}</b></p>}
      <Assign t={t} me={me} reload={reload} onError={onError} />
      <Tags t={t} reload={reload} onError={onError} />
      {t.chat_id && <Customer t={t} />}
      {hist.length > 0 && (
        <details className="history"><summary>Müşterinin diğer talepleri ({hist.length})</summary>
          {hist.map(h => <button key={h.id} className="link" onClick={() => onSelect(h.id)}>#{h.id} {h.title} · {h.merged_into ? 'birleştirildi' : { acik: 'açık', cozuldu: 'yanıtlandı', kapali: 'kapatıldı' }[h.status]}{h.rating ? ` · ${'★'.repeat(h.rating)}` : ''}</button>)}
        </details>
      )}
      <h3>Müşteri mesajı</h3>
      <pre>{t.message}</pre>
      <Thread t={t} />
      {t.chat_id && <Transcript t={t} />}
      <h3>{t.status === 'acik' ? 'Cevap taslağı' : 'Gönderilen cevap'}</h3>
      {t.needs_human && t.status === 'acik' && <p className="warn">İnsan kontrolü gerekli: kurallarda yeterli dayanak yok veya güven düşük.</p>}
      {t.status === 'acik' && canned.length > 0 && (
        <select aria-label="Hazır cevap" value="" onChange={e => { const c = canned.find(x => x.id === Number(e.target.value)); c && setReply(r => r.trim() ? r + '\n\n' + c.text : c.text) }}>
          <option value="">Hazır cevap ekle…</option>{canned.map(c => <option key={c.id} value={c.id}>{c.title}</option>)}
        </select>
      )}
      <textarea value={reply} onChange={e => setReply(e.target.value)} readOnly={t.status !== 'acik'} rows={7} />
      <div className="conf"><span>Güven %{t.confidence}</span><i><u style={{ width: t.confidence + '%' }} /></i></div>
      <div className="row">
        {t.status === 'acik'
          ? <button className="primary" disabled={!reply.trim()} onClick={() => act('/resolve', { json: { reply, email: byMail } })}>Onayla ve çöz</button>
          : <button onClick={() => act('/reopen', { method: 'POST' })}>Yeniden aç</button>}
        {t.status === 'cozuldu' && <button onClick={() => act('/close', { method: 'POST' })}>Kapat</button>}
        {t.status === 'acik' && t.email && me.mail && <label className="row"><input type="checkbox" checked={byMail} onChange={e => setByMail(e.target.checked)} /> Müşteriye e-posta ile de gönder</label>}
        <button onClick={() => navigator.clipboard.writeText(reply)}>Kopyala</button>
        {t.status === 'acik' && mergeTargets.length > 0 && (
          <span className="row">
            <select aria-label="Birleştirilecek ticket" value={into} onChange={e => setInto(e.target.value)}>
              <option value="">Başka ticket'a birleştir…</option>
              {mergeTargets.map(x => <option key={x.id} value={x.id}>#{x.id} {x.title.slice(0, 40)}{x.email === t.email && t.email ? ' (aynı müşteri)' : ''}</option>)}
            </select>
            <button disabled={!into} onClick={merge}>Birleştir</button>
          </span>
        )}
        {admin && <button className="danger" onClick={() => confirm('Ticket silinsin mi?') && act('', { method: 'DELETE' })}>Sil</button>}
      </div>
      <Action t={t} reload={reload} onError={onError} admin={admin} />
      <Notes t={t} onError={onError} />
      {t.sources.length > 0 && <>
        <h3>Kaynaklar</h3>
        {t.sources.map((s, i) => <details key={i}><summary>{s.doc}</summary><pre>{s.text}</pre></details>)}
      </>}
    </div>
  )
}

function Bars({ title, data, labels }) {
  const max = Math.max(1, ...Object.values(data))
  return (
    <div className="card">
      <h3>{title}</h3>
      {Object.entries(labels).map(([k, l]) => (
        <div className="bar" key={k}>
          <span>{l}</span><i><u className={'u-' + k} style={{ width: (data[k] || 0) / max * 100 + '%' }} /></i><b>{data[k] || 0}</b>
        </div>
      ))}
    </div>
  )
}

function Dashboard({ stats, onError, admin }) {
  const [report, setReport] = useState('')
  const [busy, setBusy] = useState(false)
  const make = async () => {
    setBusy(true)
    try { setReport((await api('/report', { method: 'POST' })).text) } catch (x) { onError(x.message) }
    setBusy(false)
  }
  return (
    <div className="dash">
      <div className="kpis">
        {[['Açık', stats.open], ['SLA aşıldı', stats.overdue], ['İnsan bekliyor', stats.needs_human], ['Çözülen', stats.resolved], ['Memnuniyet', stats.csat.avg ? `${stats.csat.avg}/5` : '—']].map(([l, v]) => (
          <div className="card kpi" key={l}><b>{v}</b><span>{l}</span></div>
        ))}
      </div>
      <div className="grid">
        <Bars title="Aciliyet" data={stats.urgency} labels={URG} />
        <Bars title="Kategori" data={stats.category} labels={CAT} />
        <Bars title="Müşteri duygusu" data={stats.sentiment} labels={SEN} />
      </div>
      <div className="card">
        <div className="row between"><h3>Haftalık rapor</h3><span className="row"><a className="btn" href="/api/report.csv?days=30" download>CSV indir (30 gün)</a><button onClick={make} disabled={busy}>{busy ? 'Yazılıyor…' : 'Rapor üret'}</button></span></div>
        {report && <pre>{report}</pre>}
      </div>
      {admin && <Performance onError={onError} />}
      <Accuracy />
    </div>
  )
}

function Docs({ onError }) {
  const [docs, setDocs] = useState([])
  const load = useCallback(() => api('/docs').then(setDocs).catch(x => onError(x.message)), [onError])
  useEffect(() => { load() }, [load])
  const act = async (path, opt) => { try { await api(path, opt); load() } catch (x) { onError(x.message) } }
  return (
    <div className="docs">
      <div className="row between">
        <p className="muted">Cevap taslakları bu belgelere bakılarak yazılır.</p>
        <label className="btn primary">Belge yükle (PDF, TXT, MD)
          <input type="file" accept=".pdf,.txt,.md" hidden onChange={e => { const f = e.target.files[0]; e.target.value = ''; f && act('/docs', { file: f }) }} />
        </label>
      </div>
      {docs.length === 0 && <p className="empty">Henüz belge yok. İade, kargo gibi işletme kurallarını yükle.</p>}
      {docs.map(d => (
        <details className="card" key={d.id}>
          <summary>{d.name}</summary>
          <pre>{d.content}</pre>
          <button className="danger" onClick={() => confirm('Belge silinsin mi?') && act('/docs/' + d.id, { method: 'DELETE' })}>Sil</button>
        </details>
      ))}
    </div>
  )
}

function Mascot({ alert, onAlert }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [log, setLog] = useState([])
  const [busy, setBusy] = useState(false)
  const ask = async text => {
    if (!text.trim() || busy) return
    setQ(''); setBusy(true); setLog(l => [...l, ['me', text]])
    let out
    try { out = (await api('/ask', { json: { question: text } })).text } catch (x) { out = x.message }
    setLog(l => [...l, ['bot', out]]); setBusy(false)
  }
  return (
    <div className={'mascot' + (alert ? ' alert' : '')}>
      {alert && <button className="bubble" onClick={onAlert}>Kritik ticket: {alert.title}</button>}
      {open && (
        <div className="ask">
          <div className="log">
            {log.length === 0 && <button onClick={() => ask('Bugün en acil ne var?')}>Bugün en acil ne var?</button>}
            {log.map(([who, t], i) => <p key={i} className={who}>{t}</p>)}
            {busy && <p className="bot">Düşünüyorum…</p>}
          </div>
          <form onSubmit={e => { e.preventDefault(); ask(q) }}>
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="V.E.T.R.I.'ye sor" autoFocus />
          </form>
        </div>
      )}
      <button className="face" onClick={() => setOpen(!open)} aria-label="V.E.T.R.I. asistanı"><Bot /></button>
    </div>
  )
}

export default function App() {
  const [me, setMe] = useState(undefined)
  const [tab, setTab] = useState('tickets')
  const [tickets, setTickets] = useState([])
  const [stats, setStats] = useState(null)
  const [sel, setSel] = useState(null)
  const [search, setSearch] = useState('')
  const [flt, setFlt] = useState({ status: '', urgency: '', category: '', tag: '', mine: false })
  const [query, setQuery] = useState('')  // aramanın sunucuya giden hali (yazarken her tuşta istek atılmasın)
  const [limit, setLimit] = useState(PAGE)
  const [total, setTotal] = useState(0)
  const [critical, setCritical] = useState([])
  const [tags, setTags] = useState([])
  const [extra, setExtra] = useState(null)  // listede olmayan seçili ticket
  const [error, setError] = useState(SSO_NOTICE === SSO_MSG.bagli ? SSO_NOTICE : '')
  const [now, setNow] = useState(Date.now())
  const [copied, setCopied] = useState(false)
  const origin = useOrigin()

  const check = useCallback(() => api('/me').then(setMe).catch(() => setMe(null)), [])
  useEffect(() => { const id = setTimeout(() => setQuery(search.trim()), 250); return () => clearTimeout(id) }, [search])
  useEffect(() => { setLimit(PAGE) }, [query, flt])
  const latest = useRef(0)
  const reload = useCallback(async () => {
    const params = new URLSearchParams({ limit })
    Object.entries({ ...flt, q: query }).forEach(([k, v]) => v && params.set(k, v))
    const turn = ++latest.current
    try {
      const [t, s, c, g] = await Promise.all([api('/tickets?' + params), api('/stats'), api('/tickets?status=acik&urgency=kritik&limit=500'), api('/tags')])
      if (turn !== latest.current) return  // eski filtrenin geç gelen cevabı yenisini ezmesin
      setTickets(t); setTotal(t.total ?? t.length); setStats(s); setCritical(c); setTags(g); setNow(Date.now())
    } catch (x) { setError(x.message) }
  }, [flt, query, limit])
  useEffect(() => { check() }, [check])
  useEffect(() => {
    if (!me || me.must_2fa) return
    reload()
    const id = setInterval(reload, 5000)
    return () => clearInterval(id)
  }, [me, reload])

  const [alert, clearAlert] = useCriticalAlert(critical, !!stats)
  useNotifications(me)
  const listed = tickets.some(t => t.id === sel)
  useEffect(() => {
    if (!sel || listed) return setExtra(null)
    api(`/tickets/${sel}`).then(setExtra).catch(() => setExtra(null))
  }, [sel, listed, tickets])
  useEffect(() => { if (me?.must_2fa) setTab('account') }, [me])

  if (me === undefined) return null
  if (!me) return <Login onDone={check} />

  const admin = me.role === 'admin'
  const filtered = !!(query || flt.status || flt.urgency || flt.category || flt.tag || flt.mine)
  const current = tickets.find(t => t.id === sel) || (extra?.id === sel ? extra : null)
  const logout = async () => { await api('/logout', { method: 'POST' }); setMe(null); setTickets([]); setStats(null); setSel(null); setTab('tickets') }
  const seed = async () => { try { await api('/seed', { method: 'POST' }); reload() } catch (x) { setError(x.message) } }

  return (
    <div className="app">
      <header>
        <div className="brand">V.E.T.R.I. <span>Desk</span></div>
        <nav>
          {(me.must_2fa ? [['account', 'Hesabım']] : [['tickets', "Ticket'lar"], ['dash', 'Dashboard'], ...(admin ? [['orders', 'Siparişler'], ['docs', 'Kurallar'], ['admin', 'Yönetim']] : []), ['account', 'Hesabım']]).map(([k, l]) => (
            <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>
          ))}
        </nav>
        <button onClick={() => navigator.clipboard.writeText(`${origin}/#/p/${me.portal}`).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000) })}>{copied ? 'Kopyalandı' : 'Müşteri linkini kopyala'}</button>
        <ThemeToggle />
        <button onClick={logout}>Çıkış ({me.username})</button>
      </header>
      {me.must_2fa && <div className="alarm">Yöneticin iki adımlı doğrulamayı zorunlu kıldı. Devam etmek için aşağıdan etkinleştir.</div>}
      {error && <div className="toast" role="alert" onClick={() => setError('')}>{error}<b>×</b></div>}
      {stats?.alarms.map(a => <div className="alarm" key={a.topic}>Toplu sorun alarmı: son 24 saatte {a.count} açık ticket — {a.topic}</div>)}
      {tab === 'tickets' && !me.must_2fa && (
        <main className="split">
          <section>
            <Composer onError={setError} onCreated={t => { setSel(t.id); reload() }} />
            <input className="search" value={search} onChange={e => setSearch(e.target.value)} placeholder="Ticket ara" />
            <div className="filters">
              <select aria-label="Durum" value={flt.status} onChange={e => setFlt({ ...flt, status: e.target.value })}>
                <option value="">Tüm durumlar</option><option value="acik">Açık</option><option value="cozuldu">Yanıtlandı</option><option value="kapali">Kapatıldı</option>
              </select>
              <select aria-label="Aciliyet" value={flt.urgency} onChange={e => setFlt({ ...flt, urgency: e.target.value })}>
                <option value="">Tüm aciliyetler</option>{Object.entries(URG).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              <select aria-label="Kategori" value={flt.category} onChange={e => setFlt({ ...flt, category: e.target.value })}>
                <option value="">Tüm kategoriler</option>{Object.entries(CAT).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              {tags.length > 0 && (
                <select aria-label="Etiket" value={flt.tag} onChange={e => setFlt({ ...flt, tag: e.target.value })}>
                  <option value="">Tüm etiketler</option>{tags.map(g => <option key={g} value={g}>{g}</option>)}
                </select>
              )}
              <label className="row"><input type="checkbox" checked={flt.mine} onChange={e => setFlt({ ...flt, mine: e.target.checked })} /> Bana atananlar</label>
            </div>
            {tickets.length === 0 && stats && filtered && <div className="empty">Bu filtreyle ticket yok.</div>}
            {tickets.length === 0 && stats && !filtered && <div className="empty">Henüz ticket yok.{admin && <><br /><button onClick={seed}>Örnek veriyle dene</button></>}</div>}
            <ul className="list">
              {tickets.map(t => {
                const [time, cls] = sla(t, now)
                return (
                  <li key={t.id}>
                    <button className={`item u-${t.urgency}${t.id === sel ? ' on' : ''}${t.status !== 'acik' ? ' closed' : ''}`} onClick={() => setSel(t.id)}>
                      <b>{t.title}</b>
                      <span>{t.last_from === 'customer' && t.status === 'acik' && <em className="new">Yeni yanıt · </em>}{t.chat_id && 'Sohbet · '}{t.assignee_name && `@${t.assignee_name} · `}{URG[t.urgency]} · {CAT[t.category]} · <em className={cls}>{time}</em>{t.tags.map(g => <i key={g} className="tag">{g}</i>)}</span>
                    </button>
                  </li>
                )
              })}
            </ul>
            {total > tickets.length && (limit < 500
              ? <button onClick={() => setLimit(l => Math.min(500, l + PAGE))}>Daha fazla göster ({tickets.length}/{total})</button>
              : <p className="muted">İlk 500 kayıt gösteriliyor ({total} eşleşme). Aramayı ya da filtreyi daralt.</p>)}
          </section>
          {current
            ? <Detail key={current.id + current.status + current.draft} t={current} now={now} reload={reload} onError={setError} admin={admin} me={me} onSelect={setSel} />
            : <div className="detail empty">Detay için bir ticket seç.</div>}
        </main>
      )}
      {tab === 'dash' && stats && <Dashboard stats={stats} onError={setError} admin={admin} />}
      {tab === 'docs' && <Docs onError={setError} />}
      {tab === 'orders' && <Orders onError={setError} me={me} />}
      {tab === 'admin' && <Admin me={me} onError={setError} />}
      {tab === 'account' && <Account me={me} onError={setError} onChanged={check} />}
      <Mascot alert={alert} onAlert={() => { setSel(alert.id); setTab('tickets'); clearAlert() }} />
    </div>
  )
}
