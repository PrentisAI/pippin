/** A project, read like a document: its question as the title, a line on where it stands, what waits for you
 *  (answered here), what its runs have found as a board (supported, tentative, refuted or in doubt: every claim with
 *  the run behind it), and the runs (direction, status, cost, what each was based on). The Runs tab is the table
 *  alone; the chat, thinking, reading and notes are tabs of their own. */
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { CampaignSummary, ExperimentSummary, PendingDecision, RunOverview, TodayNeed } from '../types'
import { Need } from './TodayView'
import { EnvDefaultLine } from './environments/EnvDefaultLine'
import './project/project.css'

const STATUS: Record<string, string> = {
  completed: 'Finished', running: 'Running', starting: 'Starting', awaiting_human: 'Waiting for you', failed: 'Failed',
  error: 'Failed', stopped: 'Stopped', cancelled: 'Stopped', paused: 'Paused',
}
type Col = 'yes' | 'maybe' | 'no'
const COLS: [Col, string][] = [['yes', 'Supported'], ['maybe', 'Tentative'], ['no', 'Refuted or in doubt']]
function column(status: string): Col {
  if (/accept|support|confirm|validat|held/.test(status)) return 'yes'
  if (/refut|reject|doubt|contradict|not/.test(status)) return 'no'
  return 'maybe'
}

function runName(e: ExperimentSummary): string {
  return e.task_name || e.run_id
}

function day(at: number | null | undefined): string {
  return at ? new Date(at * 1000).toLocaleDateString('en-GB', { month: 'short', day: 'numeric' }) : ''
}

/** The question in one sentence: the objective when it is one, else the project's name. */
function question(c: CampaignSummary | null, fallback: string): { h1: string; more: string } {
  const name = c?.name || fallback
  const obj = (c?.objective || '').trim()
  if (!obj || obj === name) return { h1: name, more: '' }
  const first = obj.replace(/\s+/g, ' ').match(/^.{10,220}?[.?!](\s|$)/)?.[0].trim() ?? ''
  if (obj.length <= 200) return { h1: obj, more: '' }
  return first ? { h1: first, more: obj } : { h1: name, more: obj }
}

export function ProjectOverview({ campaignId, campaign, experiments, decisions, onOpenRun, onTalk, onDecided, mode = 'overview', onCompare, onNewRun }: {
  campaignId: string
  campaign: CampaignSummary | null
  experiments: ExperimentSummary[]
  decisions: (PendingDecision & { experiment_id: string })[]
  onOpenRun: (runId: string) => void
  /** To the project's chat, its box focused. */
  onTalk: () => void
  onDecided: () => void
  /** overview: the whole page; runs: the runs table alone */
  mode?: 'overview' | 'runs'
  onCompare?: () => void
  /** Plan the next run (the project's chat, where the front desk drafts a proposal). */
  onNewRun?: () => void
}) {
  const [runs, setRuns] = useState<RunOverview[]>([])
  const [full, setFull] = useState(false)
  const ids = experiments.map((e) => e.run_id).slice(0, 12).join(',')
  useEffect(() => {
    if (!ids) return
    let live = true
    api.results.compare(campaignId, ids.split(',')).then((r) => { if (live) setRuns(r.runs) }).catch(() => { /* the findings are a bonus */ })
    return () => { live = false }
  }, [campaignId, ids])

  const sorted = [...experiments].sort((a, b) => (b.started_at || 0) - (a.started_at || 0))
  const byId = Object.fromEntries(runs.map((r) => [r.run_id, r]))
  const nameOf = (rid: string) => { const e = experiments.find((x) => x.run_id === rid); return e ? runName(e) : rid.slice(0, 8) }
  const needs: TodayNeed[] = decisions.map((d) => {
    const e = experiments.find((x) => x.run_id === d.experiment_id)
    return { kind: 'decision', id: d.decision_id, title: d.detail?.title || d.context.split('\n')[0], detail: d.detail?.detail ?? '',
      at: d.created_at, campaign_id: campaignId, run_id: d.experiment_id, project: campaign?.name ?? '', run: e ? runName(e) : d.experiment_id,
      source: d.source, options: d.options }
  })
  // what the runs found, newest run first, each claim once
  const seen = new Set<string>()
  const claims: { statement: string; status: string; run: string; runId: string; col: Col }[] = []
  for (const r of [...runs].sort((a, b) => (b.started_at || 0) - (a.started_at || 0))) {
    for (const c of r.claims) {
      const k = c.statement.trim().toLowerCase()
      if (!k || seen.has(k)) continue
      seen.add(k)
      claims.push({ statement: c.statement, status: c.status, run: r.name || r.run_id, runId: r.run_id, col: column(c.status) })
    }
  }
  const cost = experiments.reduce((n, e) => n + (e.cost_usd || 0), 0)
  const q = question(campaign, campaignId)
  const counts = COLS.map(([k, l]) => [claims.filter((c) => c.col === k).length, l] as const).filter(([n]) => n)
  const line = [
    `${experiments.length} run${experiments.length === 1 ? '' : 's'}`,
    cost > 0 ? `$${cost.toFixed(2)} spent` : '',
    counts.length ? counts.map(([n, l]) => `${n} ${l === 'Supported' ? 'supported' : l === 'Tentative' ? 'tentative' : 'refuted or in doubt'}`).join(', ') : '',
  ].filter(Boolean).join(' · ')

  const table = experiments.length > 0 ? (
    <section className="pj-sec" aria-labelledby="pj-runs">
      <div className="pj-head"><h2 id="pj-runs">Runs</h2>
        <div className="pj-btns">
          {onCompare && experiments.length > 1 && <button className="pj-btn" type="button" onClick={onCompare}>Compare</button>}
          {onNewRun && <button className="pj-btn primary" type="button" onClick={onNewRun}>New run</button>}
        </div>
      </div>
      <div className="pj-scroll">
        <table className="pj-table">
          <thead><tr><th>Run</th><th>Direction</th><th>Status</th><th className="num">Cost</th><th>Based on</th></tr></thead>
          <tbody>
            {sorted.map((e) => {
              const o = byId[e.run_id]
              const dir = o?.proposal?.title || (o?.instruction || '').split(/(?<=[.?!])\s/)[0].slice(0, 140)
              const based = o?.based_on?.length ? o.based_on.map(nameOf).join(', ') : o?.forked_from ? `${o.forked_from.name || nameOf(o.forked_from.run_id)} (fork)` : '—'
              return (
                <tr key={e.run_id} onClick={() => onOpenRun(e.run_id)}>
                  <td><button className="pj-link" type="button" onClick={(ev) => { ev.stopPropagation(); onOpenRun(e.run_id) }}>{runName(e)}</button>
                    <div className="pj-faint">{day(e.started_at)}</div></td>
                  <td className="pj-dir">{dir || '—'}</td>
                  <td><span className={`pj-pill ${e.status === 'awaiting_human' ? 'decide' : e.status === 'completed' ? 'ok' : /running|starting/.test(e.status) ? 'run' : /fail|error/.test(e.status) ? 'bad' : ''}`}>
                    {STATUS[e.status] ?? e.status}{e.status === 'running' && e.phase ? ` · ${e.phase}` : ''}</span></td>
                  <td className="num">{e.cost_usd ? `$${e.cost_usd.toFixed(2)}` : '—'}</td>
                  <td className="pj-faint">{based}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  ) : (
    <section className="pj-sec">
      <p className="pj-calm">No run yet. {onNewRun ? <button className="pj-link" type="button" onClick={onNewRun}>Plan the first one</button> : null}{onNewRun ? ' with the project’s front desk, or think it through first under Thinking.' : ''}</p>
    </section>
  )

  if (mode === 'runs') return <div className="pj"><div className="pj-col">{table}</div></div>

  return (
    <div className="pj">
      <div className="pj-col">
        <div className="pj-crumbs">Projects / {campaign?.name || campaignId}</div>
        <h1 className="pj-h1">{q.h1}</h1>
        {q.more && (full
          ? <p className="pj-more">{q.more} <button className="pj-link" type="button" onClick={() => setFull(false)}>Less</button></p>
          : <button className="pj-link pj-more-btn" type="button" onClick={() => setFull(true)}>The whole objective</button>)}
        <p className="pj-sub">{line}{needs.length > 0 && <> · <a className="pj-wait" href="#waiting" onClick={(ev) => { ev.preventDefault(); document.getElementById('pj-waiting')?.scrollIntoView({ behavior: 'smooth' }) }}>
          {needs.length} decision{needs.length === 1 ? '' : 's'} wait{needs.length === 1 ? 's' : ''}</a></>}</p>
        <EnvDefaultLine projectId={campaignId} project={campaign?.name || campaignId} />

        {needs.length > 0 && (
          <section className="pj-sec po-wait" id="pj-waiting" aria-label="Waiting for you">
            {needs.map((n) => <Need key={n.id} need={n} onDone={onDecided} onOpenRun={(_, rid) => onOpenRun(rid)} />)}
          </section>
        )}

        {claims.length > 0 && (
          <section className="pj-sec" aria-labelledby="pj-found">
            <div className="pj-head"><h2 id="pj-found">What the runs have found</h2><span className="pj-faint">Each claim links to the run behind it</span></div>
            <div className="pj-claims">
              {COLS.map(([k, l]) => (
                <div key={k} className={`pj-colm c-${k}`}>
                  <h3><span className="pj-dot" aria-hidden="true" />{l}</h3>
                  {claims.filter((c) => c.col === k).slice(0, 8).map((c, i) => (
                    <div key={i} className="pj-claim">{c.statement}
                      <footer><button className="pj-link" type="button" onClick={() => onOpenRun(c.runId)}>{c.run}</button>{c.status ? ` · ${c.status}` : ''}</footer>
                    </div>
                  ))}
                  {!claims.some((c) => c.col === k) && <p className="pj-faint">None yet.</p>}
                </div>
              ))}
            </div>
          </section>
        )}

        {table}

        <button className="po-talk" onClick={onTalk}>Tell the project something, or ask about it<span>Project chat →</span></button>
      </div>
    </div>
  )
}
