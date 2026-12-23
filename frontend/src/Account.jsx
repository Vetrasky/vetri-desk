import { useEffect, useState } from 'react'
import { api } from './App'
import { BrowserNotify } from './notify'

export default function Account({ me, onError, onChanged }) {
  const [sso, setSso] = useState({ name: '', linked: me.sso, password: '' })
  useEffect(() => { api('/config').then(c => setSso(s => ({ ...s, name: c.sso }))).catch(() => {}) }, [])
  const linkSso = async e => {
    e.preventDefault()
    try { location.href = (await api('/sso/link', { json: { password: sso.password } })).url } catch (x) { onError(x.message) }
  }
  const unlinkSso = async () => { try { await api('/sso/link', { method: 'DELETE' }); setSso({ ...sso, linked: false }) } catch (x) { onError(x.message) } }
  const [mailNotify, setMailNotify] = useState(me.notify)
  const toggleMail = async e => {
    const on = e.target.checked
    try { await api('/notify', { json: { enabled: on } }); setMailNotify(on); onChanged?.() } catch (x) { onError(x.message) }
  }
  const [f, setF] = useState({ old: '', new: '', again: '', code: '' })
  const [msg, setMsg] = useState('')
  const [tf, setTf] = useState({ code: '', password: '' })
  const [setup, setSetup] = useState(null)
  const [recovery, setRecovery] = useState(null)
  const [totp, setTotp] = useState(me.totp)
  const [em, setEm] = useState({ email: me.email, password: '' })
  const [emMsg, setEmMsg] = useState('')
  const saveEmail = async e => {
    e.preventDefault(); setEmMsg('')
    try { await api('/email', { json: em }); setEm({ ...em, password: '' }); setEmMsg('E-posta kaydedildi.') } catch (x) { onError(x.message) }
  }
  const startSetup = async () => { try { setSetup(await api('/2fa/setup', { method: 'POST' })) } catch (x) { onError(x.message) } }
  const enable = async e => {
    e.preventDefault()
    try { setRecovery((await api('/2fa/enable', { json: { code: tf.code } })).recovery); setSetup(null); setTotp(true); setTf({ code: '', password: '' }); onChanged?.() } catch (x) { onError(x.message) }
  }
  const disable = async e => {
    e.preventDefault()
    try { await api('/2fa/disable', { json: tf }); setTotp(false); setRecovery(null); setTf({ code: '', password: '' }); onChanged?.() } catch (x) { onError(x.message) }
  }
  const submit = async e => {
    e.preventDefault()
    setMsg('')
    if (f.new !== f.again) return onError('Yeni şifreler aynı değil.')
    try {
      await api('/password', { json: { old: f.old, new: f.new, code: f.code } })
      setF({ old: '', new: '', again: '', code: '' }); setMsg('Şifre değişti. Diğer cihazlardaki oturumların kapandı.')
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
          {totp && <input placeholder="Doğrulama kodu (iki adımlı doğrulama açık)" value={f.code} required onChange={e => setF({ ...f, code: e.target.value })} />}
          <button className="primary">Şifreyi değiştir</button>
        </form>
        {msg && <p className="flash" role="status">{msg}</p>}
      </section>
      {sso.name && (
        <section className="card">
          <h3>{sso.name}</h3>
          {sso.linked
            ? <p className="row between"><span>Bu hesap {sso.name} ile bağlı; giriş ekranından tek tıkla girebilirsin.</span><button className="danger" onClick={unlinkSso}>Bağlantıyı kaldır</button></p>
            : <form className="acctform" onSubmit={linkSso}>
              <p className="muted">Şifreni onaylayıp {sso.name} hesabına bağla; sonra o hesapla tek tıkla girersin.</p>
              <input type="password" placeholder="Şifren (onay için)" value={sso.password} required autoComplete="current-password" onChange={e => setSso({ ...sso, password: e.target.value })} />
              <button className="primary">Hesabı bağla</button>
            </form>}
        </section>
      )}
      <section className="card">
        <h3>Bildirimler</h3>
        <label className="row"><input type="checkbox" checked={mailNotify} onChange={toggleMail} /> Atama ve yeni müşteri yanıtında e-posta al</label>
        {!me.mail && <p className="muted">Sunucuda SMTP ayarlı değil: e-posta gönderilmez.</p>}
        {me.mail && !me.email && <p className="muted">E-posta almak için aşağıdan adresini ekle.</p>}
        <BrowserNotify />
      </section>
      <section className="card">
        <h3>E-posta</h3>
        <p className="muted">Şifreni unutursan sıfırlama linki bu adrese gelir (sunucuda e-posta ayarlı olmalı).</p>
        <form className="acctform" onSubmit={saveEmail}>
          <input type="email" placeholder="E-posta adresin" value={em.email} required onChange={e => setEm({ ...em, email: e.target.value })} />
          <input type="password" placeholder="Şifren (onay için)" value={em.password} required autoComplete="current-password" onChange={e => setEm({ ...em, password: e.target.value })} />
          <button className="primary">Kaydet</button>
        </form>
        {emMsg && <p className="flash" role="status">{emMsg}</p>}
      </section>
      <section className="card">
        <h3>İki adımlı doğrulama {totp && <b className="chip">Açık</b>}</h3>
        <p className="muted">Şifre çalınsa bile girişi korur. Google Authenticator, Microsoft Authenticator ya da Authy gerekir.</p>
        {recovery && (
          <div className="recovery" role="status">
            <p><b>Kurtarma kodları (yalnızca şimdi görünür).</b> Telefonunu kaybedersen her biri bir kez giriş yapar. Güvenli bir yere kaydet.</p>
            <code>{recovery.join('   ')}</code>
          </div>
        )}
        {!totp && !setup && <button className="primary" onClick={startSetup}>Kurulumu başlat</button>}
        {setup && (
          <form className="acctform" onSubmit={enable}>
            <p className="muted">Uygulamada "Kurulum anahtarı gir" seç ve bu anahtarı yaz (hesap: {me.username}):</p>
            <code className="secret">{setup.secret}</code>
            <input placeholder="Uygulamadaki 6 haneli kod" inputMode="numeric" maxLength={6} value={tf.code} required onChange={e => setTf({ ...tf, code: e.target.value })} />
            <button className="primary">Doğrula ve aç</button>
          </form>
        )}
        {totp && (
          <form className="acctform" onSubmit={disable}>
            <input type="password" placeholder="Şifre" value={tf.password} required onChange={e => setTf({ ...tf, password: e.target.value })} />
            <input placeholder="Doğrulama ya da kurtarma kodu" value={tf.code} required onChange={e => setTf({ ...tf, code: e.target.value })} />
            <button className="danger">İki adımlı doğrulamayı kapat</button>
          </form>
        )}
      </section>
    </div>
  )
}
