import { useEffect, useState } from 'react'
import { api, describeError } from '../../api/client'
import type { Skill } from '../../types'
import './knowledge.css'

/** Project names by campaign id, for "Applies to" and "From". */
export function useProjectNames(): Record<string, string> {
  const [names, setNames] = useState<Record<string, string>>({})
  useEffect(() => {
    api.campaigns.list().then((cs) => setNames(Object.fromEntries(cs.map((c) => [c.campaign_id, c.name])))).catch(() => {})
  }, [])
  return names
}

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`

/** Where a skill came from, in a few words. */
export function skillFrom(sk: Skill, names: Record<string, string>): string {
  const where = sk.source_campaign ? names[sk.source_campaign] : ''
  const run = sk.source_experiment ? `run ${sk.source_experiment.slice(0, 8)}` : ''
  const at = [where, run].filter(Boolean).join(' · ')
  if (sk.origin === 'catalog') return `Catalog${sk.source?.source_name ? ` · ${sk.source.source_name}` : ''}`
  if (sk.origin === 'human') return `Your correction${at ? ` · ${at}` : ''}`
  if (sk.origin === 'self') return `Agent run${at ? ` · ${at}` : ''}`
  return 'Written by hand'
}

/** Which projects a skill is used in. */
export function skillAppliesTo(sk: Skill, names: Record<string, string>): string {
  if (sk.scope === 'experiment') return 'One run'
  if (sk.scope === 'campaign') return (sk.source_campaign && names[sk.source_campaign]) || 'One project'
  if (sk.scope === 'projects') {
    const ps = (sk.projects ?? []).map((p) => names[p] || 'a project')
    return ps.length <= 2 ? ps.join(', ') || 'No project' : `${ps.slice(0, 2).join(', ')} +${ps.length - 2}`
  }
  return 'All projects'
}

/**
 * The top of the Skills page: what the library holds by where it came from, and the skills waiting for a decision
 * (a member's skill reaches other projects once a team admin approves it).
 */
export function SkillsHead({ skills, names, onEdit, onChanged }: {
  skills: Skill[]
  names: Record<string, string>
  onEdit: (sk: Skill) => void
  onChanged: () => void
}) {
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const n = (o: string) => skills.filter((s) => (s.origin || 'manual') === o).length
  const parts = [
    n('human') ? `${n('human')} learned from your corrections` : '',
    n('self') ? `${n('self')} from the agents' own runs` : '',
    n('catalog') ? `${n('catalog')} added from shared catalogs` : '',
    n('manual') ? `${n('manual')} written by hand` : '',
  ].filter(Boolean)
  const pending = skills.filter((s) => s.approval === 'pending')
  const decide = async (sk: Skill, approve: boolean) => {
    setBusy(sk.skill_id); setError(null)
    try { await api.skills.decide(sk.skill_id, approve); onChanged(); window.dispatchEvent(new Event('pippin:needs-changed')) }
    catch (e) { setError(describeError(e)) }
    finally { setBusy(null) }
  }
  return (
    <div className="kn-head">
      <h1>Skills the agents carry between runs</h1>
      <p className="kn-sub">{skills.length ? `${plural(skills.length, 'skill')}${parts.length ? `: ${parts.join(', ')}` : ''}.` : 'No skills yet.'}</p>
      {error && <p className="kn-err">{error}</p>}
      {pending.map((sk) => (
        <div key={sk.skill_id} className="kn-review">
          <div className="kn-review-meta"><span className="kn-pill">Skill to review</span><span>{skillFrom(sk, names)}</span></div>
          <h3>{sk.name}</h3>
          {sk.description && <p>{sk.description}</p>}
          <div className="kn-btns">
            <button className="kn-btn primary" type="button" disabled={busy === sk.skill_id} onClick={() => decide(sk, true)}>Add to all projects</button>
            <button className="kn-btn" type="button" disabled={busy === sk.skill_id} onClick={() => decide(sk, false)}
              title="It stays in the project it was learned in">Only its project</button>
            <button className="kn-btn" type="button" onClick={() => onEdit(sk)}>Edit first</button>
          </div>
        </div>
      ))}
    </div>
  )
}
