import { useEffect, useState } from 'react'
import { api } from './App'

const pct = v => (v == null ? '—' : `%${v}`)
const hrs = v => (v == null ? '—' : `${v.toLocaleString('tr-TR')} sa`)
const day = d => new Date(d + 'T12:00:00').toLocaleDateString('tr-TR', { day: 'numeric', month: 'short' })

function Daily({ series }) {
  const [at, setAt] = useState(null)
  const max = Math.max(1, ...series.flatMap(d => [d.created, d.answered]))
  const d = at == null ? null : series[at]
  return (
    <figure className="daily">
      <div className="legend"><span><i className="s1" />Açılan</span><span><i className="s2" />Cevaplanan</span><span className="muted">{d ? `${day(d.date)}: ${d.created} açılan, ${d.answered} cevaplanan` : `En yüksek gün: ${max}`}</span></div>
      <div className="plot" onMouseLeave={() => setAt(null)}>
        {series.map((x, i) => (
          <button type="button" key={x.date} className={i === at ? 'on' : ''} onMouseEnter={() => setAt(i)} onFocus={() => setAt(i)} onClick={() => setAt(i)}
            aria-label={`${day(x.date)}: ${x.created} açılan, ${x.answered} cevaplanan`}>
            <i className="s1" style={{ height: `${x.created / max * 100}%` }} /><i className="s2" style={{ height: `${x.answered / max * 100}%` }} />
          </button>
        ))}
      </div>
      <div className="row between muted axis"><span>{day(series[0].date)}</span><span>{day(series[series.length - 1].date)}</span></div>
      <details><summary>Tablo olarak göster</summary>
        <table><thead><tr><th>Gün</th><th>Açılan</th><th>Cevaplanan</th></tr></thead>
          <tbody>{series.map(x => <tr key={x.date}><td>{day(x.date)}</td><td>{x.created}</td><td>{x.answered}</td></tr>)}</tbody></table>
      </details>
    </figure>
  )
}

export default function Performance({ onError }) {
  const [days, setDays] = useState(14)
  const [r, setR] = useState(null)
  useEffect(() => { api(`/performance?days=${days}&tz=${-new Date().getTimezoneOffset()}`).then(setR).catch(x => onError(x.message)) }, [days, onError])
  if (!r) return null
  return (
    <div className="card perf">
      <div className="row between"><h3>Performans</h3>
        <select aria-label="Dönem" value={days} onChange={e => setDays(Number(e.target.value))}>{[7, 14, 30].map(n => <option key={n} value={n}>Son {n} gün</option>)}</select>
      </div>
      <div className="kpis">
        {[['Açılan', r.created], ['Cevaplanan', r.answered], ['SLA uyumu', pct(r.sla_rate)], ['Ort. ilk cevap', hrs(r.first_reply_hours)]].map(([l, v]) => (
          <div className="kpi" key={l}><b>{v}</b><span>{l}</span></div>
        ))}
      </div>
      <Daily series={r.series} />
      {r.agents.length > 0 && (
        <div className="scroll">
          <table><thead><tr><th>Kişi</th><th>Cevapladığı</th><th>Açık işi</th><th>SLA uyumu</th><th>İlk cevap</th><th>Puan</th></tr></thead>
            <tbody>{r.agents.map(a => <tr key={a.name}><td>{a.name}</td><td>{a.answered}</td><td>{a.open}</td><td>{pct(a.sla_rate)}</td><td>{hrs(a.first_reply_hours)}</td><td>{a.csat ?? '—'}</td></tr>)}</tbody></table>
        </div>
      )}
    </div>
  )
}
