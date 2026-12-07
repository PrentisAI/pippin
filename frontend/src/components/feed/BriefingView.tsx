import { useCallback, useEffect, useState } from 'react'
import { api, describeError } from '../../api/client'
import type { Briefing, BriefingItem } from '../../types'
import { readPaper } from '../reader/open'
import { ago } from './common'

/** The briefings: what came in, chosen and written up by Pippin, the latest first; one can be written now. */
export function BriefingView({ onSaved, onFollowing, toast }: {
  onSaved: () => void
  onFollowing: () => void
  toast: (t: { text: string; action?: [string, () => void] }) => void
}) {
  const [briefs, setBriefs] = useState<Briefing[] | null>(null)
  const [lang, setLang] = useState<'en' | 'zh'>('en')
  const [at, setAt] = useState(0)                       // which one is shown (0: the latest)
  const [writing, setWriting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const zh = lang === 'zh'

  const load = useCallback(async () => {
    try {
      const r = await api.feed.briefings()
      setBriefs(r.briefings)
      setLang(r.lang)
    } catch (e) { setError(describeError(e)) }
  }, [])
  useEffect(() => { load() }, [load])

  const write = async () => {
    setWriting(true)
    setError(null)
    try {
      const b = await api.feed.writeBriefing(24)
      setBriefs((xs) => [b, ...(xs ?? [])])
      setAt(0)
    } catch (e) { setError(describeError(e)) } finally { setWriting(false) }
  }

  const patch = (id: string, change: Partial<BriefingItem>) => setBriefs((xs) => xs && xs.map((b) => ({
    ...b, sections: b.sections.map((s) => ({ ...s, items: s.items.map((i) => (i.item_id === id ? { ...i, ...change } : i)) })),
  })))
  const act = async (fn: () => Promise<void>) => { try { await fn() } catch (e) { setError(describeError(e)) } }
  const read = (it: BriefingItem) => act(async () => {
    const r = await api.feed.read(it.item_id)
    patch(it.item_id, { saved: true })
    onSaved()
    if (r.paper_id) readPaper({ paper: r.paper_id, space: r.space, from: zh ? '简报' : 'Briefing' })
    else window.open(it.url, '_blank', 'noopener')
  })
  const save = (it: BriefingItem) => act(async () => {
    if (it.saved) { await api.feed.unsave(it.item_id); patch(it.item_id, { saved: false }) }
    else { await api.feed.save(it.item_id, ''); patch(it.item_id, { saved: true }); toast({ text: zh ? '已存到你的 Library。' : 'Saved for later.' }) }
    onSaved()
  })
  const hide = (it: BriefingItem) => act(async () => {
    await api.feed.hide(it.item_id)
    patch(it.item_id, { hidden: true })
    toast({ text: zh ? '好的，类似的内容以后会少一些。' : 'Noted: less like this from now on.',
      action: [zh ? '撤销' : 'Undo', () => act(async () => { await api.feed.unhide(it.item_id); patch(it.item_id, { hidden: false }) })] })
  })

  const b = briefs?.[at]
  let n = 0
  return (
    <div className="bf">
      <div className="bf-bar">
        <button className="btn-sm lit-btn" disabled={writing} onClick={write}>
          {writing ? (zh ? '正在写…（约半分钟）' : 'Writing… (about half a minute)') : (zh ? '现在写一份' : 'Write one now')}</button>
        {briefs && briefs.length > 1 && (
          <select className="fd-input" style={{ width: 'auto', flex: 'none' }} value={at} onChange={(e) => setAt(Number(e.target.value))}
            aria-label={zh ? '选择一份简报' : 'Choose a briefing'}>
            {briefs.map((x, i) => <option key={x.id} value={i}>{x.title}{x.sent ? '' : (zh ? '（未推送）' : ' (not sent)')}</option>)}
          </select>
        )}
        <button className="link-btn" onClick={onFollowing}>{zh ? '来源和推送设置' : 'Sources and schedule'}</button>
      </div>
      {error && <div className="panel-message error">{error}</div>}
      {briefs && !b && !writing && (
        <div className="fd-note">{zh
          ? '还没有简报。按设定的时间会自动写一份并推送到你的聊天应用；也可以点「现在写一份」，只在这里看。'
          : 'No briefing yet. One is written at the times you set and sent to your chat app; or write one now, to read here.'}</div>
      )}
      {!briefs && <div className="fd-note">{zh ? '加载中…' : 'Loading…'}</div>}
      {b && (
        <article className="bf-doc" lang={b.lang === 'zh' ? 'zh' : 'en'}>
          <header>
            <h2>{b.title}</h2>
            <div className="lit-sub">{ago(b.at)}{b.sent ? (zh ? ' · 已推送' : ' · sent') : (zh ? ' · 只在这里' : ' · here only')}</div>
            {b.headline && <p className="bf-headline">{b.headline}</p>}
          </header>
          {b.sections.map((s, si) => (
            <section key={si} className="bf-section">
              {s.title && <h3>{s.title}</h3>}
              {s.items.map((it) => {
                n += 1
                return (
                  <div key={it.item_id} className={`bf-item${it.hidden ? ' off' : ''}`}>
                    <div className="bf-num">{n}</div>
                    <div className="bf-body">
                      <a className="bf-title" href={it.url} target="_blank" rel="noreferrer">{it.title}</a>
                      {it.gist && <p className="bf-gist">{it.gist}</p>}
                      {it.why && <p className="bf-why"><b>{zh ? '为什么值得看：' : 'Why: '}</b>{it.why}</p>}
                      {it.seen && <div className="bf-seen">{it.seen}</div>}
                      <div className="bf-links">
                        {it.links.map((l) => <a key={l.url} href={l.url} target="_blank" rel="noreferrer">{l.label}</a>)}
                      </div>
                      <div className="bf-actions">
                        {it.readable && <button className="btn-sm lit-btn" onClick={() => read(it)}>{zh ? '和 Pippin 一起读' : 'Read with Pippin'}</button>}
                        <button className="link-btn" onClick={() => save(it)}>{it.saved ? (zh ? '已存 ✓' : 'Saved ✓') : (zh ? '存下来' : 'Save')}</button>
                        {!it.hidden && <button className="link-btn" onClick={() => hide(it)}>{zh ? '不感兴趣' : 'Not interested'}</button>}
                      </div>
                    </div>
                  </div>
                )
              })}
            </section>
          ))}
        </article>
      )}
    </div>
  )
}
