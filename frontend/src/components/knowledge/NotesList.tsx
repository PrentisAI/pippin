import { useState } from 'react'
import { api, describeError } from '../../api/client'
import type { NbClip, NbNoteSummary, NbNotionPage, NbOverview, NbRecord, Verdict } from '../../types'
import { NoteInNotion, NotionCard, NotionStrip, useNotion } from '../notebook/Notion'
import { readPaper } from '../reader/open'
import './knowledge.css'

type Kind = 'all' | 'run' | 'clip' | 'mine' | 'notion'
const KINDS: [Kind, string][] = [['all', 'All'], ['run', 'Run records'], ['clip', 'Clips'], ['mine', 'Your notes'], ['notion', 'From Notion']]
const KIND_LABEL: Record<Exclude<Kind, 'all'>, string> = { run: 'Run record', clip: 'Clip', mine: 'Your note', notion: 'From Notion' }
const HELD: Record<Verdict, string> = { held: 'The hypothesis held', partly: 'The hypothesis partly held', not: 'The hypothesis did not hold', untested: 'The hypothesis was not tested' }

type Entry =
  | { kind: 'run'; at: number; cid: string; r: NbRecord }
  | { kind: 'clip'; at: number; cid: string; c: NbClip }
  | { kind: 'mine'; at: number; cid: string; n: NbNoteSummary }
  | { kind: 'notion'; at: number; cid: string; p: NbNotionPage }

function when(t: number): string {
  if (!t) return ''
  const d = new Date(t * 1000)
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000)
  if (days < 1) return d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
  if (days < 7) return d.toLocaleDateString('en-GB', { weekday: 'long' })
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric' })
}

/**
 * Notes: what you and Pip wrote down, in one list, the latest first: a record of every run (written from the run),
 * passages you clipped with your own words, and your own notes. Filtered by kind and by project; each opens in full.
 */
export function NotesList({ data, records, clips, onRun, onOpenRun, onNote, onNew, onClips, onSaved, project }: {
  data: NbOverview | null
  records: NbRecord[] | null
  clips: NbClip[]
  onRun: (cid: string, rid: string) => void
  onOpenRun: (cid: string, rid: string) => void
  onNote: (id: string) => void
  onNew: () => void
  onClips: () => void
  onSaved: () => void
  /** One project's notes only (its Notes tab): no page header, no project chips. */
  project?: string
}) {
  const [kind, setKind] = useState<Kind>('all')
  const [chosen, setProj] = useState('all')
  const proj = project ?? chosen
  // Notion: pages you shared show here (read only), your notes can go there
  const [nt, setNt, loadNotion] = useNotion()
  const [said, setSaid] = useState('')
  const fromNotion = nt?.connected && nt.reading ? nt.pages : []
  const writeOn = async (p: NbNotionPage) => {
    try { const n = await api.notebook.newNote({ title: `On “${p.title}”`, campaign_id: p.campaign_id || project || '' }); onNote(n.note_id) }
    catch (e) { setSaid(describeError(e)) }
  }
  const names: Record<string, string> = Object.fromEntries((data?.projects ?? []).map((p) => [p.campaign_id, p.name]))
  const all: Entry[] = [
    ...(records ?? []).map((r): Entry => ({ kind: 'run', at: r.started_at ?? 0, cid: r.campaign_id, r })),
    ...clips.map((c): Entry => ({ kind: 'clip', at: c.updated_at || c.created_at, cid: c.campaign_id, c })),
    ...(data?.notes ?? []).map((n): Entry => ({ kind: 'mine', at: n.updated_at || n.created_at, cid: n.campaign_id, n })),
    ...fromNotion.map((p): Entry => ({ kind: 'notion', at: p.at, cid: p.campaign_id, p })),
  ].sort((a, b) => b.at - a.at)
  const projects = project ? [] : [...new Set(all.map((e) => e.cid).filter((c) => c && names[c]))]
  const list = all.filter((e) => (kind === 'all' || e.kind === kind) && (proj === 'all' || e.cid === proj))
  const loading = !data || !records

  return (
    <div className="kn-page">
      {!project && <div className="kn-crumbs">Knowledge / Notes</div>}
      {!project ? <header className="kn-hub">
        <div>
          <h1>Notes</h1>
          <p className="kn-sub">What you and Pip wrote down: a record of every run, passages you clipped with your own words beside them, and your own notes. Everything links back to its run and its paper.</p>
        </div>
        <div className="kn-btns">
          <button className="kn-btn primary" type="button" onClick={onNew}>New note</button>
          <button className="kn-btn" type="button" onClick={onSaved} title="Links, posts and files you saved, with the claims taken from them">Saved links</button>
        </div>
      </header> : (
        <div className="kn-hub"><p className="kn-sub">The run records, clips and notes of this project: the same as Notes, filtered to it.</p>
          <div className="kn-btns"><button className="kn-btn" type="button" onClick={onNew}>New note</button><button className="kn-btn" type="button" onClick={onSaved}>All notes</button></div></div>
      )}
      {!project && <NotionStrip nt={nt} setNt={setNt} said={said} />}
      {project && said && <p className="kn-foot" aria-live="polite">{said}</p>}
      <div className="kn-filters">
        <div className="kn-chips" role="group" aria-label="Kind">
          {KINDS.filter(([k]) => k !== 'notion' || fromNotion.length > 0).map(([k, t]) => <button key={k} type="button" className={`kn-chip${kind === k ? ' on' : ''}`} aria-pressed={kind === k} onClick={() => setKind(k)}>{t}</button>)}
        </div>
        {projects.length > 0 && (
          <div className="kn-chips" role="group" aria-label="Project">
            {['all', ...projects].map((c) => (
              <button key={c} type="button" className={`kn-chip${proj === c ? ' on' : ''}`} aria-pressed={proj === c} onClick={() => setProj(c)}>
                {c === 'all' ? 'All projects' : names[c]}</button>
            ))}
          </div>
        )}
      </div>
      <section className="kn-list" aria-label="Notes">
        {loading ? <p className="kn-calm">Loading…</p>
          : !list.length ? <p className="kn-calm">{all.length ? 'Nothing of this kind here yet.'
            : 'Nothing written down yet. A record is written here for every run you start; clip a passage in the reader, or write a note.'}</p>
          : list.map((e) => {
            const head = (
              <div className="kn-nk"><span className="kn-kind">{KIND_LABEL[e.kind]}</span>{!project && e.cid && names[e.cid] ? <span>{names[e.cid]}</span> : null}<span>{when(e.at)}</span></div>
            )
            if (e.kind === 'run') {
              const r = e.r
              const rows: [string, string][] = [
                ['Idea', r.idea], ['Hypothesis', r.hypothesis], ['Expected', r.expected.join(' · ')],
                ['Found', r.found.join(' · ') || (r.status === 'completed' ? 'No results recorded' : 'Not yet: the run is still going')],
                ['You said', r.you_said],
              ].filter(([, v]) => v) as [string, string][]
              return (
                <article key={`r-${r.campaign_id}-${r.run_id}`} className="kn-card k-run">
                  {head}
                  <h3>{r.name}</h3>
                  {rows.length > 0 && <dl className="kn-rec">{rows.map(([k, v]) => <div key={k}><dt className={k === 'You said' ? 'you' : ''}>{k}</dt><dd>{v}</dd></div>)}</dl>}
                  <p className="kn-foot">{[r.held ? HELD[r.held] : '', r.report ? 'Report written' : '', r.clips ? `${r.clips} clip${r.clips === 1 ? '' : 's'}` : '', r.has_note ? 'Your notes on it' : ''].filter(Boolean).join(' · ')}</p>
                  <div className="kn-acts">
                    <button className="kn-q strong" type="button" onClick={() => onRun(r.campaign_id, r.run_id)}>The whole record →</button>
                    <button className="kn-q" type="button" onClick={() => onOpenRun(r.campaign_id, r.run_id)}>Open the run</button>
                  </div>
                </article>
              )
            }
            if (e.kind === 'notion') {
              return <NotionCard key={`nt-${e.p.id}`} p={e.p} project={!project && e.cid ? names[e.cid] : undefined} onOpenRun={onOpenRun} onWrite={writeOn} />
            }
            if (e.kind === 'clip') {
              const c = e.c
              return (
                <article key={`c-${c.clip_id}`} className="kn-card k-clip">
                  {head}
                  <blockquote className="kn-clip"><p>“{c.quote}”</p><cite>{c.paper_title || c.paper_id} · p. {c.page_index + 1}</cite></blockquote>
                  {c.words && <p className="kn-mine"><b>Your words</b>{c.words}</p>}
                  <div className="kn-acts">
                    <button className="kn-q strong" type="button" onClick={() => readPaper({ paper: c.paper_id, space: c.space || 'global', from: 'Notes', quote: c.quote, page: c.page_index })}>
                      Open at p. {c.page_index + 1} →</button>
                    <button className="kn-q" type="button" onClick={onClips}>All clips</button>
                  </div>
                </article>
              )
            }
            const n = e.n
            return (
              <article key={`n-${n.note_id}`} className="kn-card k-mine">
                {head}
                <h3>{n.title || 'Untitled'}</h3>
                {n.preview && <p className="kn-dek">{n.preview}</p>}
                <div className="kn-acts"><button className="kn-q strong" type="button" onClick={() => onNote(n.note_id)}>Keep writing →</button>
                  <NoteInNotion n={n} nt={nt} onSent={(x) => { setSaid(x); loadNotion() }} /></div>
              </article>
            )
          })}
      </section>
    </div>
  )
}
