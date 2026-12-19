import { useState } from 'react'
import { api, useOrigin } from './App'

function Snippet({ title, code }) {
  const [done, setDone] = useState(false)
  return (
    <div>
      <div className="row between"><h3>{title}</h3>
        <button onClick={() => navigator.clipboard.writeText(code).then(() => { setDone(true); setTimeout(() => setDone(false), 1500) })}>{done ? 'Kopyalandı' : 'Kopyala'}</button>
      </div>
      <pre>{code}</pre>
    </div>
  )
}

export default function Integration({ me, onImported, onError }) {
  const [key, setKey] = useState(me.apikey)
  const [msg, setMsg] = useState('')
  const origin = useOrigin()
  const local = /^(localhost|127\.|0\.0\.0\.0|\[::1\])/.test(new URL(origin).hostname)
  const demo = `${origin}/demo-magaza.html?t=${me.portal}`
  const widget = `<script src="${origin}/widget.js" data-token="${me.portal}" async></script>`
  const curl = [
    `curl -X POST ${origin}/api/v1/orders \\`,
    `  -H "Authorization: Bearer ${key}" -H "Content-Type: application/json" \\`,
    `  -d '{"no":"TS-1001","customer":"Ayşe Yılmaz","email":"ayse@ornek.com","product":"Kulaklık","status":"kargoda","amount":1450}'`,
  ].join('\n')
  const upload = async file => {
    try {
      const r = await api('/orders/import', { file })
      setMsg(`${r.upserted} sipariş eklendi veya güncellendi` + (r.error_count ? `; ${r.error_count} satır geçersiz (${r.errors[0]})` : ''))
      onImported()
    } catch (x) { onError(x.message) }
  }
  const rotate = async () => {
    if (!confirm('Eski anahtar çalışmaz olacak. Devam edilsin mi?')) return
    try { setKey((await api('/apikey/rotate', { method: 'POST' })).apikey) } catch (x) { onError(x.message) }
  }
  return (
    <details className="card" open>
      <summary>Mağaza entegrasyonu</summary>
      <div className="integ">
        <p className="muted">Bu bölüm, gerçek bir mağazayı (kendi siteniz, Shopify, WooCommerce vb.) bu sisteme bağlar. İki parçası var:
          <br /><b>1. Sohbet balonu:</b> aşağıdaki kodu mağazanın web sitesine yapıştırırsın; müşteriler sitede destek balonunu görür. Kod, sohbete değil sitenin HTML'ine yapıştırılır.
          <br /><b>2. Siparişler:</b> mağaza siparişlerini API veya CSV ile buraya gönderir; müşteri sipariş no + e-postasıyla girince bot yalnızca onun siparişlerine bakar. Sipariş numarasını mağaza üretir.</p>
        {local && <p className="warn">Bu panel şu an yalnızca bu bilgisayardan açık ({origin}). Müşteri linki ve balon kodu başka cihazlarda çalışmaz; internete açmak için <b>internete-ac.bat</b> dosyasını çalıştır ve paneli çıkan adresten aç.</p>}
        <p><a className="btn" href={demo} target="_blank" rel="noreferrer">Örnek mağaza sayfasını aç</a> <span className="muted">Balonun gerçek bir sitede nasıl göründüğünü dener.</span></p>
        <Snippet title="1. Sohbet balonu kodu (mağaza sitesinin sayfa sonuna)" code={widget} />
        <Snippet title="2. Siparişleri mağaza sisteminden gönder (API)" code={curl} />
        <div className="row">
          <label className="btn">CSV ile toplu yükle
            <input type="file" accept=".csv,text/csv" hidden onChange={e => { const f = e.target.files[0]; e.target.value = ''; f && upload(f) }} />
          </label>
          <button className="danger" onClick={rotate}>API anahtarını yenile</button>
        </div>
        <p className="muted">CSV ilk satırı: customer, email, product, status, amount ve isteğe bağlı no (virgül veya noktalı virgül). no varsa aynı numaralı sipariş güncellenir; yoksa her satıra rastgele numara verilir.</p>
        {msg && <p className="muted">{msg}</p>}
      </div>
    </details>
  )
}
