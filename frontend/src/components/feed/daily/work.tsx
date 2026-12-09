import { useCallback, useEffect, useState } from 'react'
import { api, describeError } from '../../../api/client'
import { PHASES, isActiveStatus } from '../../../types'
import type { CampaignSummary, ExperimentSummary, TodayView } from '../../../types'

/* Your projects as the Feed shows them: what waits on you (/today's needs), what is running in every project, and
 * what changed since yesterday, grouped by project. */

export interface Running { project: CampaignSummary; run: ExperimentSummary }
export interface Work {
  today: TodayView | null
  projects: CampaignSummary[]
  running: Running[]
  error: string | null
  reload: () => void
}

export function useWork(): Work {
  const [today, setToday] = useState<TodayView | null>(null)
  const [projects, setProjects] = useState<CampaignSummary[]>([])
  const [running, setRunning] = useState<Running[]>([])
  const [error, setError] = useState<string | null>(null)
  const reload = useCallback(() => {
    api.today.get().then(setToday).catch((e) => setError(describeError(e)))
    api.campaigns.list().then(async (cs) => {
      setProjects(cs)
      const busy = cs.filter((c) => c.active_experiments > 0)
      const runs = await Promise.all(busy.map((c) => api.campaigns.get(c.campaign_id)
        .then((d) => d.experiments.filter((e) => isActiveStatus(e.status)).map((run) => ({ project: c, run })))
        .catch(() => [] as Running[])))
      setRunning(runs.flat())
    }).catch((e) => setError(describeError(e)))
  }, [])
  useEffect(() => {
    reload()
    const t = window.setInterval(reload, 30000)
    window.addEventListener('pippin:needs-changed', reload)
    return () => { window.clearInterval(t); window.removeEventListener('pippin:needs-changed', reload) }
  }, [reload])
  return { today, projects, running, error, reload }
}

export function runName(r: ExperimentSummary): string {
  return r.task_name || r.run_id
}

/** The phases as a strip: done, now, later. */
export function MiniRail({ phase }: { phase: string }) {
  const at = PHASES.findIndex((p) => p.key === phase)
  return (
    <div className="mini-rail" aria-hidden="true">
      {PHASES.map((p, i) => <i key={p.key} className={at < 0 ? '' : i < at ? 'd' : i === at ? 'n' : ''} />)}
    </div>
  )
}

export function phaseLabel(phase: string): string {
  return PHASES.find((p) => p.key === phase)?.label ?? (phase ? phase[0].toUpperCase() + phase.slice(1) : 'Starting')
}

export function since(at: number): string {
  const s = Math.max(0, Date.now() / 1000 - at)
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60)
  return d ? `${d} d ${h} h` : h ? `${h} h ${m} min` : `${m} min`
}

export function clock(at: number): string {
  const d = new Date(at * 1000)
  return d.toDateString() === new Date().toDateString()
    ? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString('en-GB', { weekday: 'short' })
}

/** today.changed by project: [project id or '', its name, the changes]. */
export function changesByProject(w: Work): [string, string, TodayView['changed']][] {
  const out = new Map<string, TodayView['changed']>()
  for (const c of w.today?.changed ?? []) {
    const k = c.campaign_id || ''
    out.set(k, [...(out.get(k) ?? []), c])
  }
  return [...out.entries()].map(([k, cs]) => [k, k ? (w.projects.find((p) => p.campaign_id === k)?.name ?? 'A project') : 'Library and notes', cs])
}
