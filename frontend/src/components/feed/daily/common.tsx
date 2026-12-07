import { useCallback, useEffect, useRef, useState } from 'react'
import { api, describeError } from '../../../api/client'
import type { FeedItem, FeedView, Following } from '../../../types'
import { readPaper } from '../../reader/open'
import { ago } from '../common'
import './daily.css'
import PippinMark from '../../PippinMark'

/* What the Feed pages share: going to another page, a toast with Undo, the item actions (Save, Not for me, Read with
 * Pip), and the small pieces of the prototype's reading column (rubric, masthead, the line on where it came from). */

export type FeedPage = 'brief' | 'feed' | 'feed-news' | 'feed-papers' | 'sources' | 'library' | 'memory'

export function goPage(page: FeedPage | 'chat' | 'skills') {
  window.dispatchEvent(new CustomEvent('aurora:open-page', { detail: page }))
}
/** A project (or one of its runs) in the console. */
export function goProject(campaignId: string, runId?: string) {
  window.dispatchEvent(new CustomEvent('aurora:open-run', { detail: { campaignId, runId } }))
}
/** A page of the feed asks Sources to open on a daily, with something said to Pip already in the box. */
export function goSources(daily: 'news' | 'papers', say = '') {
  try { sessionStorage.setItem('pippin.sources', JSON.stringify({ daily, say })) } catch { /* private window */ }
  goPage('sources')
}

export interface Toast { text: string; undo?: () => void }
export function useToast(): [(t: Toast) => void, React.ReactNode] {
  const [t, setT] = useState<Toast | null>(null)
  const timer = useRef<number>(0)
  const show = useCallback((x: Toast) => {
    window.clearTimeout(timer.current)
    setT(x)
    timer.current = window.setTimeout(() => setT(null), x.undo ? 5000 : 2600)
  }, [])
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const node = t ? (
    <div className="fp-toast" role="status">
      <span>{t.text}</span>
      {t.undo && <button type="button" onClick={() => { const u = t.undo!; setT(null); u() }}>Undo</button>}
    </div>
  ) : null
  return [show, node]
}

/** The feed (the last three days, ranked against your projects) and what you follow. */
export function useFeed() {
  const [feed, setFeed] = useState<FeedView | null>(null)
  const [following, setFollowing] = useState<Following | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = useCallback(() => {
    api.feed.get().then(setFeed).catch((e) => setError(describeError(e)))
    api.feed.following().then(setFollowing).catch(() => {})
  }, [])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (!feed?.refreshing) return
    const t = window.setInterval(() => api.feed.get().then(setFeed).catch(() => {}), 4000)
    return () => window.clearInterval(t)
  }, [feed?.refreshing])
  return { feed, setFeed, following, error, load }
}

/** Today's items when there are any (fetched in the last day and a half), else the last days'. */
export function fresh(items: FeedItem[]): { items: FeedItem[]; today: boolean } {
  const since = Date.now() / 1000 - 36 * 3600
  const now = items.filter((i) => (i.fetched_at || 0) >= since)
  return now.length ? { items: now, today: true } : { items, today: false }
}

export const byRel = (a: FeedItem, b: FeedItem) => (b.rel - a.rel) || ((b.published_at || b.fetched_at) - (a.published_at || a.fetched_at))

/** Save, Not for me and Read with Pip on an item, each with Undo where it can be undone. */
export function useItemActions(setFeed: React.Dispatch<React.SetStateAction<FeedView | null>>, toast: (t: Toast) => void) {
  const patch = useCallback((id: string, change: Partial<FeedItem>) =>
    setFeed((f) => f && { ...f, items: f.items.map((x) => x.item_id === id ? { ...x, ...change } : x) }), [setFeed])
  const fail = useCallback((e: unknown) => toast({ text: describeError(e) }), [toast])
  const save = useCallback(async (it: FeedItem) => {
    try {
      if (it.saved) {
        const before = it.saved
        await api.feed.unsave(it.item_id); patch(it.item_id, { saved: null })
        toast({ text: 'Taken out of the Library.', undo: async () => { const r = await api.feed.save(it.item_id, before.campaign_id); patch(it.item_id, { saved: r.saved }) } })
      } else {
        const cid = it.fits[0]?.campaign_id || it.campaign_id || ''
        const r = await api.feed.save(it.item_id, cid).catch((e) => { if (!cid) throw e; return api.feed.save(it.item_id, '') })
        patch(it.item_id, { saved: r.saved })
        window.dispatchEvent(new Event('aurora:knowledge-changed'))
        toast({ text: r.saved.campaign_id ? `Saved to the Library and to ${r.saved.project}.` : 'Saved to the Library.',
          undo: async () => { await api.feed.unsave(it.item_id); patch(it.item_id, { saved: null }) } })
      }
    } catch (e) { fail(e) }
  }, [patch, toast, fail])
  const hide = useCallback(async (it: FeedItem) => {
    try {
      await api.feed.hide(it.item_id)
      setFeed((f) => f && { ...f, items: f.items.filter((x) => x.item_id !== it.item_id) })
      toast({ text: 'Hidden. Things like it will rank lower.', undo: async () => { await api.feed.unhide(it.item_id); api.feed.get().then(setFeed).catch(() => {}) } })
    } catch (e) { fail(e) }
  }, [setFeed, toast, fail])
  const read = useCallback(async (it: FeedItem) => {
    try {
      let cid = it.saved ? it.saved.campaign_id : (it.fits[0]?.campaign_id || '')
      const r = await api.feed.save(it.item_id, cid).catch((e) => { if (!cid) throw e; cid = ''; return api.feed.save(it.item_id, '') })
      patch(it.item_id, { saved: r.saved })
      if (r.paper_id) readPaper({ paper: r.paper_id, space: cid || 'global', from: 'Feed' })
      else window.open(it.url, '_blank', 'noopener')
    } catch (e) { fail(e) }
  }, [patch, fail])
  return { save, hide, read }
}

export function Rubric({ label, tone }: { label: React.ReactNode; tone?: 'decide' | 'ok' | 'run' | 'note' | 'audit' | 'idle' }) {
  return <div className="rubric">{tone && <span className={`rdot tone-${tone}`} />}<span>{label}</span></div>
}

export function Quiet({ it, actions }: { it: FeedItem; actions: ReturnType<typeof useItemActions> }) {
  return (
    <span className="acts-q">
      <button className="qbtn" type="button" aria-pressed={!!it.saved} onClick={() => actions.save(it)}
        title={it.saved ? 'Saved to the Library' : 'Save to the Library (and to the project it fits)'}>{it.saved ? 'Saved ✓' : 'Save'}</button>
      <button className="qbtn" type="button" onClick={() => actions.hide(it)} title="Show fewer like this">Not for me</button>
    </span>
  )
}

/** Why it is here: the project it touches (or none) and one sentence. */
export function ForYou({ it }: { it: FeedItem }) {
  const fit = it.fits[0]
  const why = fit?.why || it.why
  if (!why && !fit) return null
  return (
    <div className={`foryou tone-${fit ? 'run' : 'idle'}`}>
      {fit ? <span className="fy-label">{fit.project}</span> : <span className="fy-label">Beyond your projects</span>}
      {why && <span>{why}</span>}
    </div>
  )
}

export const PAPER_SOURCES = ['arxiv', 'hf', 'scholar']
export const NEWS_SOURCES = ['x', 'social', 'blogs', 'code', 'video', 'discussions', 'forums']

/** When the dailies are written, in words ("every morning at 07:00", "at 07:00 and 19:00"). */
export function schedule(f: Following | null): string {
  const d = f?.digest
  if (!d) return ''
  const t = d.at2 ? `at ${d.at} and ${d.at2}` : `every day at ${d.at}`
  return d.skip ? `${t}, skipped when nothing is worth your time` : t
}

/** Where a daily comes from, and the way to change it. */
export function SrcLine({ following, daily }: { following: Following | null; daily: 'news' | 'papers' }) {
  if (!following) return null
  const on = following.sources.filter((s) => (daily === 'papers' ? PAPER_SOURCES : NEWS_SOURCES).includes(s)).length
  const n = on + (daily === 'papers' ? following.people.length : following.rss.length + (following.x_pages?.length || 0))
  return (
    <div className="srcline">
      <span>From {n} source{n === 1 ? '' : 's'}{schedule(following) ? ` · written ${schedule(following)}` : ''}</span>
      <button className="linkish" type="button" onClick={() => goSources(daily)}>Sources and focus</button>
    </div>
  )
}

export function Endmark({ text, daily }: { text: string; daily: 'news' | 'papers' }) {
  const [say, setSay] = useState('')
  return (
    <footer className="endmark">
      <span aria-hidden="true">· · ·</span>
      <p>{text}</p>
      <form className="tell-inline" onSubmit={(e) => { e.preventDefault(); goSources(daily, say.trim()) }}>
        <input type="text" value={say} onChange={(e) => setSay(e.target.value)} placeholder="Tell Pip what you want more or less of…" aria-label="Tell Pip what you want more or less of" />
        <button className="btn sm" type="submit">Tell Pip</button>
      </form>
      <button className="qbtn" type="button" onClick={() => goSources(daily)}>See all sources</button>
    </footer>
  )
}

export function itemWhen(it: FeedItem): string {
  return ago(it.published_at || it.fetched_at)
}

/** Pip: a small apple who reads (with a book, where it reads with you). */
/** Pip, the small apple who reads: the shared mark, here with its book when asked. */
export function Pip({ size = 40, book = false }: { size?: number; book?: boolean }) {
  return <PippinMark size={size} book={book} />
}

export const MODULE_ICONS = {
  orchard: <svg viewBox="0 0 24 24"><circle cx="8" cy="9" r="4.5" /><path d="M8 13.5V21" /><circle cx="17" cy="8" r="3.5" /><path d="M17 11.5V21M3 21h18" /></svg>,
  picks: <svg viewBox="0 0 24 24"><path d="M12 8C10 5.5 5 5.5 4.5 10C4 15 7 20 10 20.5C11 20.7 11.5 20 12 20S13 20.7 14 20.5C17 20 20 15 19.5 10C19 5.5 14 5.5 12 8Z" /><path d="M12 8C12 6 12.5 4.5 14 3" /></svg>,
  fence: <svg viewBox="0 0 24 24"><path d="M5 21V7l2-2.5L9 7v14M15 21V7l2-2.5L19 7v14M3 10.5h18M3 16h18" /></svg>,
}

export const today = () => new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })
export const minutes = (n: number, per: number) => Math.max(1, Math.round(n * per))
