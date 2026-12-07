/** A run's seven phases as a rail: done (✓), the one it is in, skipped, and those to come. Hovering a phase says
 *  what it is for. Which phases were skipped comes from the run's settings. */
import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { PHASES, type RunOverview } from '../../types'
import './run.css'

/** What a run set out to do and how it was set up (its direction, skipped phases), fetched once per run. */
export function useRunOverview(campaignId: string, runId: string, tick = 0): RunOverview | null {
  const [o, setO] = useState<RunOverview | null>(null)
  useEffect(() => {
    let live = true
    api.results.compare(campaignId, [runId]).then((r) => { if (live) setO(r.runs[0] ?? null) }).catch(() => {})
    return () => { live = false }
  }, [campaignId, runId, tick])
  return o
}

export function RunRail({ phase, status, skip }: { phase: string; status: string; skip: string[] }) {
  const at = PHASES.findIndex((p) => p.key === phase)
  const over = /completed|failed|error|stopped|cancelled/.test(status)
  return (
    <ol className="rr" aria-label="Phases">
      {PHASES.map((p, i) => {
        const ran = !skip.includes(p.key)
        const state = i === at && !over ? 'now'
          : (at >= 0 && i < at) || over ? (ran ? 'done' : 'skip')
          : 'todo'
        return (
          <li key={p.key} className={`rr-ph ${state}`} title={p.desc} aria-current={state === 'now' ? 'step' : undefined}>
            <span className="rr-bar" aria-hidden="true" />
            <b>{p.label}</b>
            <span className="rr-st">{state === 'done' ? '✓ done' : state === 'now' ? (status === 'awaiting_human' ? 'waiting for you' : 'now') : state === 'skip' ? 'skipped' : ''}</span>
          </li>
        )
      })}
    </ol>
  )
}
