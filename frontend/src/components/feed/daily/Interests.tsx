import { useEffect, useRef, useState } from 'react'
import { api, describeError } from '../../../api/client'
import type { FeedSettings } from '../../../api/client'
import type { FeedInterest, Following } from '../../../types'
import { ago } from '../common'

const CJK = /[぀-ヿ㐀-䶿一-鿿가-힯]/

/** How long ago, in weeks and months past a week ("3 weeks ago"). */
function long(ts: number): string {
  const d = Math.floor((Date.now() / 1000 - ts) / 86400)
  if (d < 7) return ago(ts)
  if (d < 60) return `${Math.round(d / 7)} weeks ago`
  return `${Math.round(d / 30)} months ago`
}

/** A textarea that grows with what is written in it. */
function Grow(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const ref = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { const el = ref.current; if (el) { el.style.height = 'auto'; el.style.height = `${el.scrollHeight}px` } }, [props.value])
  return <textarea ref={ref} rows={1} {...props} />
}

export function Switch({ on, label, onChange, disabled }: { on: boolean; label: string; onChange: () => void; disabled?: boolean }) {
  return <button className="sw" type="button" role="switch" aria-checked={on} aria-label={label} title={label} disabled={disabled} onClick={onChange} />
}

function Term({ k, onDrop, note }: { k: string; onDrop?: () => void; note?: string }) {
  return (
    <span className="term">{k}{note && <small>{note}</small>}
      {onDrop && <button className="x" type="button" onClick={onDrop} aria-label={`Stop searching for ${k}`} title="Stop searching for this">×</button>}
    </span>
  )
}

/** A form that adds one search: a small dashed pill. */
function AddTerm({ onAdd, label }: { onAdd: (k: string) => void; label: string }) {
  const [v, setV] = useState('')
  return (
    <form className="addterm" onSubmit={(e) => { e.preventDefault(); const k = v.trim(); if (k) { onAdd(k); setV('') } }}>
      <input value={v} onChange={(e) => setV(e.target.value)} placeholder="+ add a word" aria-label={label} />
    </form>
  )
}

/**
 * What you are into lately: a list, each a word, a topic or a few sentences, with the searches Pip made from it. Pause,
 * edit or remove any one; drop a search or add your own. Below, the topics Pip takes from your projects (one switch),
 * and the keywords added on the old Sources page, if any.
 */
export function Interests({ f, change, lastFound }: {
  f: Following
  change: (label: string, body: FeedSettings) => Promise<void>
  /** what each search found in the last round, to say how an interest is doing */
  lastFound: Record<string, number>
}) {
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState('')
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const list = f.interests ?? []
  const save = (label: string, next: FeedInterest[]) => change(label, { interests: next })
  /** a change from a click: a failure is shown by the page */
  const fire = (p: Promise<void>) => { p.catch(() => {}) }
  const put = (id: string, fn: (x: FeedInterest) => FeedInterest | null) =>
    list.map((x) => (x.id === id ? fn(x) : x)).filter((x): x is FeedInterest => !!x)

  const add = async () => {
    const text = draft.trim()
    if (!text || busy) return
    setBusy('new'); setError(''); setNote('')
    try {
      const r = await api.feed.readInterest(text)
      await save(r.terms.length === 1 ? 'Added; 1 new search' : `Added; ${r.terms.length} new searches`,
        [...list, { text, on: true, terms: r.terms.map((k) => ({ k })) } as FeedInterest])
      setDraft(''); setNote(r.note)
    } catch (e) { setError(describeError(e)) } finally { setBusy('') }
  }
  const edit = async () => {
    if (!editing) return
    const text = editing.text.trim(), old = list.find((x) => x.id === editing.id)
    if (!text || !old) return
    if (text === old.text) { setEditing(null); return }
    setBusy(editing.id); setError(''); setNote('')
    try {
      const r = await api.feed.readInterest(text)
      const mine = old.terms.filter((t) => t.mine)
      const terms = [...r.terms.map((k) => ({ k })), ...mine.filter((m) => !r.terms.some((k) => k.toLowerCase() === m.k.toLowerCase()))]
      await save('Saved; Pip redid its searches', put(old.id, (x) => ({ ...x, text, terms })))
      setEditing(null); setNote(r.note)
    } catch (e) { setError(describeError(e)) } finally { setBusy('') }
  }

  const since = (x: FeedInterest) => x.on ? `Since ${long(x.at)}`.replace('Since just now', 'Added just now') : `Paused ${long(x.paused_at)}`
  const doing = (x: FeedInterest) => {
    if (!x.on) return ''
    const got = x.terms.map((t) => lastFound[t.k]).filter((n): n is number => n != null)
    if (!got.length) return 'searched in the next round'
    const n = got.reduce((a, b) => a + b, 0)
    return n ? `${n} found in the last round` : 'nothing new in the last round'
  }
  const derived = f.from_objectives ? f.derived.filter((d) => d.keywords.length) : []
  return (
    <div className="into">
      <div className="ints">
        {list.map((x) => editing?.id === x.id ? (
          <div key={x.id} className="int">
            <div className="int-edit">
              <Grow value={editing.text} autoFocus aria-label="What you're into" onChange={(e) => setEditing({ ...editing, text: e.target.value })}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); edit() } if (e.key === 'Escape') setEditing(null) }} />
              <div className="btns">
                <button className="btn primary sm" type="button" disabled={!!busy || !editing.text.trim()} onClick={edit}>{busy === x.id ? 'Reading…' : 'Save'}</button>
                <button className="qbtn" type="button" onClick={() => setEditing(null)}>Cancel</button>
                <small>Pip reads it again and redoes its searches.</small>
              </div>
            </div>
          </div>
        ) : (
          <div key={x.id} className={`int${x.on ? '' : ' off'}`}>
            <div className="int-top">
              <div className="int-text">{x.text}</div>
              <Switch on={x.on} label={x.on ? 'Pause: Pip stops looking for this' : 'Resume: Pip looks for this again'}
                onChange={() => fire(save(x.on ? 'Paused; Pip stops looking for it' : 'Pip looks for it again', put(x.id, (y) => ({ ...y, on: !y.on }))))} />
            </div>
            <div className="terms">
              {x.terms.map((t) => (
                <Term key={t.k} k={t.k} note={CJK.test(t.k) ? 'for Bilibili and Xiaohongshu' : undefined}
                  onDrop={() => fire(save(`Stopped searching for “${t.k}”`, put(x.id, (y) => ({ ...y, terms: y.terms.filter((z) => z.k !== t.k) }))))} />
              ))}
              <AddTerm label={`Add a search for “${x.text.slice(0, 40)}”`}
                onAdd={(k) => fire(save(`Searching for “${k}” too`, put(x.id, (y) => ({ ...y, terms: [...y.terms.filter((z) => z.k.toLowerCase() !== k.toLowerCase()), { k, mine: true }] }))))} />
            </div>
            <div className="int-meta">
              <span>{since(x)}{doing(x) ? ` · ${doing(x)}` : ''}</span><span className="sp" />
              <button className="qbtn" type="button" onClick={() => setEditing({ id: x.id, text: x.text })}>Edit</button>
              <button className="qbtn" type="button" onClick={() => fire(save('Removed, with its searches', put(x.id, () => null)))}>Remove</button>
            </div>
          </div>
        ))}
        <div className="int-new">
          <Grow value={draft} onChange={(e) => setDraft(e.target.value)} aria-label="Something you're into"
            placeholder={list.length ? 'Something else you’re into: a word, a topic, or a few sentences…' : 'What are you into lately? A word, a topic, or a few sentences, in any language…'}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); add() } }} />
          <div className="row"><small>Add as many as you like. Press Return to add.</small>
            <button className="btn primary sm" type="button" disabled={!draft.trim() || !!busy} onClick={add}>{busy === 'new' ? 'Reading…' : 'Add'}</button></div>
        </div>
      </div>
      {note && <p className="beyond-note" role="status">{note}</p>}
      {error && <p className="err">{error}</p>}

      <div className="from-proj">
        <div className="grp-h">
          <Switch on={f.from_objectives} label="Also look for your projects' topics"
            onChange={() => fire(change(f.from_objectives ? 'Only what you wrote' : 'Your projects’ topics too', { from_objectives: !f.from_objectives }))} />
          <span><b>And from your projects</b>, kept up to date as they change</span>
        </div>
        {f.from_objectives && (derived.length ? (
          <div className="terms">{derived.flatMap((d) => d.keywords.slice(0, 4).map((k) => <Term key={d.project + k} k={k} note={d.project} />))}</div>
        ) : <p className="beyond-note">Pip reads your projects’ questions at the next refresh.</p>)}
      </div>
      {f.keywords.length > 0 && (
        <div className="from-proj">
          <div className="grp-h"><b>Keywords you added before</b></div>
          <div className="terms">{f.keywords.map((k) => (
            <Term key={k} k={k} onDrop={() => fire(change(`Stopped searching for “${k}”`, { keywords: f.keywords.filter((x) => x !== k) }))} />
          ))}</div>
        </div>
      )}
    </div>
  )
}
