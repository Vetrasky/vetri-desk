import { useState } from 'react'
import { api } from './App'

export default function Tags({ t, reload, onError }) {
  const [text, setText] = useState('')
  const save = async tags => {
    try { await api(`/tickets/${t.id}/tags`, { json: { tags } }); setText(''); reload() } catch (x) { onError(x.message) }
  }
  const add = e => {
    e.preventDefault()
    text.trim() && save([...t.tags, text])
  }
  return (
    <div className="tags">
      {t.tags.map(g => <span className="chip" key={g}>{g}<button className="link" aria-label={`${g} etiketini kaldır`} onClick={() => save(t.tags.filter(x => x !== g))}>×</button></span>)}
      <form onSubmit={add}><input value={text} maxLength={24} onChange={e => setText(e.target.value)} placeholder="+ etiket" aria-label="Etiket ekle" /></form>
    </div>
  )
}
