import { useCallback, useEffect, useState } from 'react'
import { api, describeError } from '../api/client'
import type { FeedItem, FeedKind, FeedView, Following, LibraryView as Library, LitCheck, LitSearch } from '../types'
import { ago, askFrontDesk, initialsOf, useToast } from './feed/common'
import { FeedCard, type FeedActions } from './feed/FeedCard'
import { FollowingView } from './feed/FollowingView'
import { PaperTriage } from './feed/PaperTriage'
import { ReferenceCheck } from './ReferenceCheck'
import { ScholarView } from './feed/ScholarView'
import { PaperLinks } from './LiteratureView'
import { ZoteroDialog } from './ZoteroDialog'
import { readPaper } from './reader/open'
import { FirstTip } from '../onboarding/FirstTip'

const KINDS: [FeedKind | 'all', string][] = [['all', 'All'], ['paper', 'Papers'], ['post', 'Posts'], ['blog', 'Blogs'], ['code', 'Code'], ['video', 'Videos'], ['discussion', 'Discussions']]
const SOURCE_ORDER = ['arxiv', 'openalex', 's2', 'hf', 'bluesky', 'mastodon', 'rss', 'x', 'discussion']

/** The Library: what you saved (the default), searching the indexes, checking references, and every new item the
 *  feed brought in (the dailies under Feed are written from the same items). */
export function LibraryView({ onOpenProject }: { onOpenProject: (campaignId: string) => void }) {
  const [sub, setSub] = useState<null | 'following' | { person: string } | { find: string }>(null)
  const [tab, setTab] = useState<'feed' | 'saved' | 'search' | 'refs'>('saved')
  const [feed, setFeed] = useState<FeedView | null>(null)
  const [lib, setLib] = useState<Library | null>(null)
  const [kind, setKind] = useState<FeedKind | 'all'>('all')
  const [project, setProject] = useState('all')
  const [unfold, setUnfold] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [zotero, setZotero] = useState(false)
  const [adding, setAdding] = useState(false)
  const [triage, setTriage] = useState(false)
  const [, toast, toastNode] = useToast()

  const [following, setFollowing] = useState<Following | null>(null)
  const loadFeed = useCallback(() => {
    api.feed.get().then(setFeed).catch((e) => setError(describeError(e)))
    api.feed.following().then(setFollowing).catch(() => {})
  }, [])
  const loadSaved = useCallback(() => {
    api.library.get().then(setLib).catch((e) => setError(describeError(e)))
  }, [])
  useEffect(() => { loadFeed(); loadSaved() }, [loadFeed, loadSaved])
  // while the sources are being asked, look again every few seconds
  useEffect(() => {
    if (!feed?.refreshing) return
    const t = setInterval(loadFeed, 3000)
    return () => clearInterval(t)
  }, [feed?.refreshing, loadFeed])

  const patch = (id: string, change: Partial<FeedItem>) =>
    setFeed((f) => f && { ...f, items: f.items.map((x) => x.item_id === id ? { ...x, ...change } : x) })
  const act = async (fn: () => Promise<unknown>) => {
    setError(null)
    try { await fn() } catch (e) { toast({ text: describeError(e) }) }
  }
  const actions: FeedActions = {
    projects: feed?.projects ?? [],
    spaces: feed?.spaces ?? [],
    onSave: (it, cid) => act(async () => {
      const before = it.saved
      const r = await api.feed.save(it.item_id, cid)
      patch(it.item_id, { saved: r.saved })
      loadSaved()
      const undo = async () => {
        if (before) await api.feed.save(it.item_id, before.campaign_id); else await api.feed.unsave(it.item_id)
        patch(it.item_id, { saved: before }); loadSaved()
      }
      toast({ text: cid ? `Saved to ${r.saved.project}.${r.in_literature ? ` It is now on ${r.saved.project}’s Literature page.` : ''}` : 'Saved for later.', action: ['Undo', undo] })
    }),
    onUnsave: (it) => act(async () => { await api.feed.unsave(it.item_id); patch(it.item_id, { saved: null }); loadSaved() }),
    onBring: (it, space, name) => act(async () => {
      await api.feed.bring(it.item_id, space)
      toast({ text: `Added to ${space === 'global' ? 'your own ideas' : `${name}’s brainstorm`}.`,
        action: ['Open', () => window.dispatchEvent(new CustomEvent('pippin:open-brainstorm', { detail: space }))] })
    }),
    onAsk: (it, cid) => act(async () => {
      const r = await api.feed.ask(it.item_id, cid)
      askFrontDesk(r.campaign_id, r.ref)
    }),
    onHide: (it) => act(async () => {
      await api.feed.hide(it.item_id)
      setFeed((f) => f && { ...f, items: f.items.filter((x) => x.item_id !== it.item_id) })
      toast({ text: 'Hidden. Similar items will rank lower.', action: ['Undo', async () => { await api.feed.unhide(it.item_id); loadFeed() }] })
    }),
    onPerson: (pid) => setSub({ person: pid }),
    onRead: (it, fitCid) => act(async () => {
      // kept where it already is, else in the project it fits; one you cannot add to (an example) goes to your own
      let cid = it.saved ? it.saved.campaign_id : fitCid
      const r = await api.feed.save(it.item_id, cid).catch((e) => { if (!cid) throw e; cid = ''; return api.feed.save(it.item_id, '') })
      patch(it.item_id, { saved: r.saved })
      loadSaved()
      if (r.paper_id) readPaper({ paper: r.paper_id, space: cid || 'global', from: 'Library' })
      else window.open(it.url, '_blank', 'noopener')
    }),
  }

  if (sub === 'following' || (sub && 'find' in sub)) {
    return <FollowingView onBack={() => { setSub(null); loadFeed() }} onPerson={(pid) => setSub({ person: pid })}
      find={sub !== 'following' ? sub.find : ''} />
  }
  if (sub && 'person' in sub) {
    return <ScholarView personId={sub.person} onBack={() => { setSub(null); loadFeed() }} onFollowing={() => setSub('following')}
      onOpenProject={onOpenProject} />
  }

  const items = feed?.items ?? []
  if (triage) {
    return <div className="team-page lib-page fd-page"><PaperTriage items={items} onClose={() => { setTriage(false); loadFeed() }} onChanged={loadSaved} /></div>
  }
  const pool = items.filter((x) => unfold || !x.folded)
  const shown = pool.filter((x) => (kind === 'all' || x.kind === kind) && (project === 'all' || x.fits.some((f) => f.campaign_id === project)))
  const folded = items.filter((x) => x.folded).length
  const inFeed = (feed?.projects ?? []).filter((p) => items.some((x) => x.fits.some((f) => f.campaign_id === p.campaign_id)))
  const savedCount = lib?.papers.length ?? 0
  const today = feed ? new Date(feed.date * 1000).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' }) : ''

  return (
    <div className="team-page lib-page fd-page">
      <FirstTip id="library" doc="concepts/literature.md">
        <b>The Library.</b> The papers of all your projects — the ones agents cite, each checked against the scholarly indexes,
        and the ones you add — with your notes and Zotero. The feed shows what is new from the people and topics you follow.
      </FirstTip>
      {/* the title, its buttons and the tabs stay in view while the page scrolls */}
      <div className="lib-top">
      <div className="lib-head">
        <div><h1>Library</h1>
          <p className="lib-sub">Papers and pages you saved, from the feed, the browser extension or Zotero.{lib ? ` ${lib.papers.length} item${lib.papers.length === 1 ? '' : 's'}, ${lib.papers.filter((p) => (p.kind ?? 'paper') === 'paper' && p.found_in.length).length} verified.` : ''}</p></div>
        <div className="bs-row">
          <button className="btn-sm lit-btn" onClick={() => setAdding(true)}>Add a paper or page</button>
          <button className="btn-sm lit-btn" onClick={() => setZotero(true)}>Zotero</button>
        </div>
      </div>
      <div className="team-tabs" role="tablist">
        <button role="tab" aria-selected={tab === 'saved'} className={tab === 'saved' ? 'on' : ''} onClick={() => setTab('saved')}>Saved · {savedCount}</button>
        <button role="tab" aria-selected={tab === 'search'} className={tab === 'search' ? 'on' : ''} onClick={() => setTab('search')}>Search</button>
        <button role="tab" aria-selected={tab === 'refs'} className={tab === 'refs' ? 'on' : ''} onClick={() => setTab('refs')}
          title="Before you submit: whether each reference of a manuscript exists, was retracted, and says what you cite it for">Check references</button>
        <button role="tab" aria-selected={tab === 'feed'} className={tab === 'feed' ? 'on' : ''} onClick={() => setTab('feed')}
          title="Every item the feed brought in, with filters; the News and Paper dailies under Feed are written from them">All new items</button>
      </div>
      </div>
      {zotero && <ZoteroDialog onClose={() => { setZotero(false); loadSaved() }} />}
      {adding && <AddToLibrary onClose={() => setAdding(false)} onAdded={() => { loadSaved(); toast({ text: 'Added to your library.' }) }} />}
      {error && <div className="panel-message error" style={{ margin: '8px 0' }}>{error}</div>}

      <div className={tab === 'feed' ? 'fd-cols' : 'fd-one'}>
        <div className="fd-main">
          {tab === 'feed' && (
            <>
              <div className="fd-dayline">
                <b>Today, {today} · picked for your projects</b>
                <span className="fd-mono">{feed?.refreshing ? 'gathering…' : `${shown.length} shown`}</span>
              </div>
              <FeedFollows f={following} onChange={() => setSub('following')} onFind={(q) => setSub({ find: q })}
                onTopic={(t) => act(async () => {
                  const f = following
                  if (!f) return
                  const arxiv = /^[a-z-]+\.[A-Za-z-]+$/.test(t)
                  setFollowing(await api.feed.settings(arxiv ? { topics: [...f.topics, t] } : { keywords: [...f.keywords, t] }))
                  toast({ text: `Following “${t}”. What is new on it comes into the feed at the next look.`, action: ['Look now', () => act(async () => { await api.feed.refresh(); loadFeed() })] })
                })}
                onFeed={(url) => act(async () => { setFollowing(await api.feed.addRss(url)); toast({ text: 'Following the feed.' }) })} />
              {(() => {
                const fresh = items.filter((x) => x.kind === 'paper' && !x.saved).length
                return fresh > 0 && <button className="tr-open" onClick={() => setTriage(true)}>
                  <span><b>Go through {fresh} new paper{fresh > 1 ? 's' : ''}, one at a time</b>Skip, keep or read each, with the keyboard or a swipe</span><span aria-hidden="true">→</span></button>
              })()}
              <div className="fd-status">
                {feed?.refreshing ? 'Asking your sources and ranking what is new against your projects…'
                  : feed?.last ? <>Updated {ago(feed.last)} · <button className="link-btn" onClick={() => act(async () => { await api.feed.refresh(); loadFeed() })}>Look again now</button></>
                    : feed ? 'Not gathered yet.' : 'Loading…'}
              </div>
              <div className="lit-chips" role="group" aria-label="Type">
                {KINDS.map(([k, l]) => <button key={k} className={`lit-chip${kind === k ? ' on' : ''}`} aria-pressed={kind === k} onClick={() => setKind(k)}>{l}</button>)}
              </div>
              {inFeed.length > 0 && (
                <div className="lit-chips" role="group" aria-label="Project">
                  {[{ campaign_id: 'all', name: 'All projects' }, ...inFeed].map((p) => (
                    <button key={p.campaign_id} className={`lit-chip${project === p.campaign_id ? ' on' : ''}`} aria-pressed={project === p.campaign_id}
                      onClick={() => setProject(p.campaign_id)}>{p.name}</button>
                  ))}
                </div>
              )}
              {shown.map((it) => <FeedCard key={it.item_id} it={it} project={project} actions={actions} />)}
              {feed && !shown.length && !feed.refreshing && (
                <div className="fd-note">
                  {!items.length && !feed.following_anything
                    ? <>Nothing is followed yet. <button className="link-btn" onClick={() => setSub('following')}>Follow people, topics and feeds</button>; the feed ranks what they publish against your projects.</>
                    : !items.length ? 'Nothing new came in over the last days. The sources are asked again every few hours.'
                      : 'Nothing left for this filter today.'}
                </div>
              )}
              {!unfold && folded > 0 && (
                <button className="btn-sm lit-btn fd-unfold" onClick={() => setUnfold(true)}>Show {folded} less relevant item{folded > 1 ? 's' : ''}</button>
              )}
            </>
          )}

          {tab === 'saved' && (
            <SavedTab lib={lib} onOpenProject={onOpenProject} onChanged={loadSaved} />
          )}
          {tab === 'search' && <SearchTab lib={lib} onChanged={loadSaved} />}
          {tab === 'refs' && <ReferenceCheck />}
        </div>

        {tab === 'feed' && <aside className="fd-side">
          <section className="fd-box">
            <div className="fd-box-head"><h3>Following</h3><button className="link-btn" onClick={() => setSub('following')}>Manage</button></div>
            {(feed?.people ?? []).map((p) => (
              <button key={p.person_id} className="fd-person" onClick={() => setSub({ person: p.person_id })}>
                <span className="bs-avatar">{p.initials || initialsOf(p.name)}</span>
                <span className="fd-person-main"><span>{p.name}</span><span className="lit-sub">{p.activity}</span></span>
                {(p.fresh ?? 0) > 0 && <span className="fd-mono fd-fresh">{p.fresh} new</span>}
              </button>
            ))}
            {feed && !feed.people.length && <div className="lit-sub">Nobody yet. <button className="link-btn" onClick={() => setSub('following')}>Follow someone</button>: their papers, posts, blog and what others say about their work.</div>}
          </section>
          <section className="fd-box">
            <h3>Briefing</h3>
            {feed && (() => {
              const d = feed.digest
              const where = [d.to !== 'console' ? d.label : '', d.chat && d.linked.length ? 'your chat app' : ''].filter(Boolean)
              const when = d.at2 ? `${d.at} and ${d.at2}` : d.at
              return where.length
                ? <div className="fd-small">Every day at {when}: what bears on your work and what your field is talking about, written up with links, to <b>{where.join(' and ')}</b>.</div>
                : <div className="fd-small">Shown only here. <button className="link-btn" onClick={() => setSub('following')}>Send it to your chat app or a channel</button>.</div>
            })()}
            <div className="lit-sub">Chosen from arXiv, HF Daily Papers and X against your topics, projects and notebook. “Not interested” teaches it.</div>
          </section>
          {feed && (
            <section className="fd-small lit-sub">Sources today
              <div className="fd-mono fd-counts">
                {SOURCE_ORDER.filter((k) => k in feed.counts || k === 'x').map((k) => (
                  <span key={k}>{feed.sources[k] ?? k} {feed.counts[k] ?? (k === 'x' ? 'off' : 0)}</span>
                ))}
              </div>
              {Object.entries(feed.problems).map(([k, v]) => <div key={k} className="fd-warn">! {v}</div>)}
            </section>
          )}
        </aside>}
      </div>
      {toastNode}
    </div>
  )
}

const KIND_LABEL: Record<string, string> = { page: 'Page', blog: 'Blog', post: 'Post', code: 'Code', video: 'Video', discussion: 'Discussion' }

/** Everything you keep: papers, and pages (blogs, posts, code, any page) with the snapshot taken when they were saved;
 *  each opens in Pippin's reader. */
function SavedTab({ lib, onOpenProject, onChanged }: { lib: Library | null; onOpenProject: (cid: string) => void; onChanged: () => void }) {
  const [project, setProject] = useState('all')
  const [kind, setKind] = useState<'all' | 'papers' | 'pages'>('all')
  if (!lib) return <div className="lit-sub">Loading…</div>
  const isPage = (p: Library['papers'][number]) => !!p.kind && p.kind !== 'paper'
  const pages = lib.papers.filter(isPage).length
  const papers = lib.papers.filter((p) => (project === 'all' || (project === 'mine' ? p.mine : p.projects.some((x) => x.campaign_id === project)))
    && (kind === 'all' || (kind === 'pages') === isPage(p)))
  const save = async (paperId: string, campaignId: string) => { await api.library.save(paperId, campaignId); onChanged() }
  return (
    <>
      <div className="team-note">Papers and pages saved to a project also appear on that project’s Literature page. A page is kept as it was when you saved it, to read and annotate here.</div>
      <div className="lit-chips" role="group" aria-label="Project" style={{ marginTop: 12 }}>
        {[['all', 'Everything'], ['mine', 'Only mine'], ...lib.projects.filter((p) => lib.papers.some((x) => x.projects.some((y) => y.campaign_id === p.campaign_id))).map((p) => [p.campaign_id, p.name])].map(([k, l]) => (
          <button key={k} className={`lit-chip${project === k ? ' on' : ''}`} aria-pressed={project === k} onClick={() => setProject(k)}>{l}</button>
        ))}
      </div>
      {pages > 0 && (
        <div className="lit-chips" role="group" aria-label="Kind">
          {([['all', 'Papers and pages'], ['papers', 'Papers'], ['pages', `Pages · ${pages}`]] as const).map(([k, l]) => (
            <button key={k} className={`lit-chip${kind === k ? ' on' : ''}`} aria-pressed={kind === k} onClick={() => setKind(k)}>{l}</button>
          ))}
        </div>
      )}
      <div className="lib-list">
        {papers.map((p) => (
          <article key={p.paper_id} className="lib-card">
            <div className="lib-title-row">
              {isPage(p) && <span className={`fd-badge k-${p.kind}`}>{KIND_LABEL[p.kind ?? 'page'] ?? 'Page'}</span>}
              <button className="lit-title lib-open" onClick={() => readPaper({ paper: p.paper_id, space: 'global', from: 'Library' })}
                title="Read it in Pippin">{p.title}</button>
            </div>
            <div className="lit-sub">{isPage(p) ? [p.authors[0], p.site, p.published?.slice(0, 10)].filter(Boolean).join(' · ') : p.byline}
              {p.cites_per_year != null && ` · ${p.cites_per_year} cit/yr`} · <span className="lit-key">{p.key}</span> <PaperLinks p={p} /></div>
            <div className="lib-tags">
              {p.mine && <span className="lit-tag">yours</span>}
              {p.in_zotero && <span className="lit-zot" title="In your Zotero">Z ✓</span>}
              {p.projects.map((x) => <button key={x.campaign_id} className="lit-tag lib-proj" onClick={() => onOpenProject(x.campaign_id)}>{x.name}</button>)}
              <SaveTo projects={lib.projects.filter((x) => !p.projects.some((y) => y.campaign_id === x.campaign_id))} mine={p.mine}
                onSave={(cid) => save(p.paper_id, cid)} onRemoveMine={async () => { await api.library.remove(p.paper_id); onChanged() }} />
            </div>
          </article>
        ))}
        {!papers.length && <div className="lit-empty">Nothing here yet. Search above, add a paper by DOI or arXiv ID with “Add a paper”, save a page from the browser extension or the feed, bring a collection in with “Zotero”, or let the agents bring papers into your projects.</div>}
      </div>
    </>
  )
}

function SearchTab({ lib, onChanged }: { lib: Library | null; onChanged: () => void }) {
  const [q, setQ] = useState('')
  const [results, setResults] = useState<LitSearch | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null)
  const search = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!q.trim()) return
    setBusy(true)
    setMessage(null)
    try { setResults(await api.library.search(q.trim())) } catch (err) { setMessage({ tone: 'error', text: describeError(err) }) } finally { setBusy(false) }
  }
  const save = async (paperId: string, campaignId: string, label: string) => {
    try {
      const r = await api.library.save(paperId, campaignId)
      setMessage({ tone: 'ok', text: r.added ? `Saved to ${label}.` : `Already in ${label}.` })
      if (results) setResults({ ...results, papers: results.papers?.map((p) => p.paper_id === paperId && !campaignId ? { ...p, in_library: true } : p) })
      onChanged()
    } catch (err) { setMessage({ tone: 'error', text: describeError(err) }) }
  }
  return (
    <>
      <form className="team-row-form" onSubmit={search}>
        <input placeholder="Search OpenAlex, arXiv, Crossref and Semantic Scholar" aria-label="Search" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
        <button className="btn-sm btn-modify" disabled={busy || !q.trim()}>{busy ? 'Searching…' : 'Search'}</button>
      </form>
      {message && <div className={`panel-message ${message.tone}`} style={{ margin: '8px 0' }}>{message.text}</div>}
      {results && (
        <div className="lib-list">
          {results.failed.length > 0 && <div className="team-note">{results.failed.join(', ')} did not answer; results come from {results.reached.join(', ') || 'no index'}.</div>}
          {(results.papers ?? []).map((p) => (
            <article key={p.paper_id} className="lib-card">
              <div className="lit-title">{p.title}</div>
              <div className="lit-sub">{p.byline}{p.cites_per_year != null && ` · ${p.cites_per_year} cit/yr`} · <span className="lit-ok">✓ {p.found_in.join(', ')}</span> <PaperLinks p={p} /></div>
              {p.abstract && <p className="lib-abstract">{p.abstract.split(' ').slice(0, 60).join(' ')}{p.abstract.split(' ').length > 60 ? '…' : ''}</p>}
              <div className="lib-tags">
                {p.in_library && <span className="lit-tag">yours</span>}
                <SaveTo projects={lib?.projects ?? []} mine={!!p.in_library} onSave={(cid, label) => save(p.paper_id, cid, label)} />
              </div>
            </article>
          ))}
          {!results.papers?.length && <div className="lit-empty">Nothing found.</div>}
        </div>
      )}
    </>
  )
}

function SaveTo({ projects, mine, onSave, onRemoveMine }: {
  projects: { campaign_id: string; name: string }[]
  mine: boolean
  onSave: (campaignId: string, label: string) => void
  onRemoveMine?: () => void
}) {
  return (
    <span className="lib-save">
      {!mine && <button className="btn-sm lit-btn" onClick={() => onSave('', 'your library')}>Save</button>}
      {projects.length > 0 && (
        <select aria-label="Add to a project" value="" onChange={(e) => { const p = projects.find((x) => x.campaign_id === e.target.value); if (p) onSave(p.campaign_id, p.name) }}>
          <option value="">Add to a project…</option>
          {projects.map((p) => <option key={p.campaign_id} value={p.campaign_id}>{p.name}</option>)}
        </select>
      )}
      {mine && onRemoveMine && <button className="link-btn" onClick={onRemoveMine}>Remove from yours</button>}
    </span>
  )
}

/** Add a paper to your own library: a DOI, an arXiv ID or link, or a title; it is checked first. */
function AddToLibrary({ onClose, onAdded }: { onClose: () => void; onAdded: () => void }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [check, setCheck] = useState<LitCheck | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', esc)
    return () => document.removeEventListener('keydown', esc)
  }, [onClose])
  const add = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await api.library.add({ text: text.trim() })
      setCheck(r.check)
      if (r.added) { onAdded(); onClose() }
    } catch (err) { setError(describeError(err)) } finally { setBusy(false) }
  }
  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <form className="modal lit-modal" role="dialog" aria-modal="true" aria-label="Add a paper or a page" onMouseDown={(e) => e.stopPropagation()} onSubmit={add}>
        <div className="modal-title">Add a paper or a page to your library</div>
        <div className="modal-body">
          <input autoFocus placeholder="A DOI, an arXiv ID, a paper’s title, or any page’s link" aria-label="Paper or page" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="modal-hint">A paper is checked in OpenAlex, Crossref, arXiv and Semantic Scholar first. Any other link (a blog, a post, a README) is kept as a page, as it is now, to read and annotate here.</div>
          {check && check.status !== 'verified' && <div className="modal-error">Not added: {check.reason || 'no index has a paper like this'}.</div>}
          {error && <div className="modal-error">{error}</div>}
        </div>
        <div className="modal-actions">
          <button type="button" className="btn-sm" onClick={onClose}>Cancel</button>
          <button className="btn-sm btn-approve" disabled={busy || text.trim().length < 4}>{busy ? 'Checking…' : 'Check and add'}</button>
        </div>
      </form>
    </div>
  )
}

/** What the feed follows, in a line at its top, with a box to follow more: what comes in depends on it. */
function FeedFollows({ f, onChange, onFind, onTopic, onFeed }: {
  f: Following | null
  onChange: () => void
  onFind: (who: string) => void
  onTopic: (topic: string) => void
  onFeed: (url: string) => void
}) {
  const [q, setQ] = useState('')
  if (!f) return null
  const v = q.trim()
  const url = /^https?:\/\//.test(v)
  const parts = [
    f.people.length ? `${f.people.length} ${f.people.length === 1 ? 'person' : 'people'}` : '',
    f.topics.length + f.keywords.length ? `${f.topics.length + f.keywords.length} topic${f.topics.length + f.keywords.length === 1 ? '' : 's'}` : '',
    f.from_objectives ? 'your projects’ objectives' : '',
    [f.sources.includes('hf') && f.hf ? 'HF Daily Papers' : '', f.sources.includes('x') ? 'X' : '',
      f.sources.includes('blogs') && f.rss.length ? `${f.rss.length} feed${f.rss.length === 1 ? '' : 's'}` : ''].filter(Boolean).join(' and '),
  ].filter(Boolean)
  const go = (what: 'person' | 'topic') => {
    if (!v) return
    setQ('')
    if (url) onFeed(v); else if (what === 'person') onFind(v); else onTopic(v)
  }
  return (
    <section className="fd-follows" aria-label="What your feed follows">
      <div className="fd-follows-line">
        <span><b>Your feed follows</b> {parts.length ? parts.join(', ') : 'nothing yet'}.
          {' '}What comes in below is picked from them.</span>
        <button className="link-btn" onClick={onChange}>See and change all</button>
      </div>
      <form className="fd-follows-add" onSubmit={(e) => { e.preventDefault(); go('person') }}>
        <input className="fd-input" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Follow a person, a topic or a feed"
          placeholder="Follow someone (a name, ORCID or profile link), a topic, or a blog’s feed" />
        {url ? <button className="btn-sm btn-approve" disabled={!v}>Follow this feed</button> : <>
          <button className="btn-sm btn-approve" disabled={!v} title="Their papers, posts, blog and what others say about their work">Find this person</button>
          <button type="button" className="btn-sm lit-btn" disabled={!v} onClick={() => go('topic')}
            title="Words or an arXiv category (cs.CL): new work on it, ranked against your projects">Follow as a topic</button>
        </>}
      </form>
    </section>
  )
}
