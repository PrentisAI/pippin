import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import './shell.css'

/* The left bar of the console (prototype v24): Ask Pip, then groups (Chat, Feed, Knowledge, Projects) that fold
 * away. A folded group still shows what matters on its title (what waits on you, the projects' dots), and which are
 * folded is kept in this browser. */

const FOLDED = 'pippin.navFolded'

export function useFolded(): [Set<string>, (id: string) => void] {
  const [folded, setFolded] = useState<Set<string>>(() => {
    try { return new Set(JSON.parse(localStorage.getItem(FOLDED) || '[]') as string[]) } catch { return new Set() }
  })
  const toggle = useCallback((id: string) => setFolded((f) => {
    const n = new Set(f)
    if (n.has(id)) n.delete(id); else n.add(id)
    try { localStorage.setItem(FOLDED, JSON.stringify([...n])) } catch { /* private window */ }
    return n
  }), [])
  return [folded, toggle]
}

export function NavGroup({ id, title, folded, onToggle, sum, children }: {
  id: string
  title: string
  folded: boolean
  onToggle: (id: string) => void
  /** shown on the title while the group is folded */
  sum?: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <div className={`ngroup${folded ? ' folded' : ''}`} data-group={id}>
      <button type="button" className="gtoggle" aria-expanded={!folded} aria-controls={`gb-${id}`} onClick={() => onToggle(id)}>
        <span className="chev" aria-hidden="true">▾</span><span className="gt">{title}</span>
        {folded && sum ? <span className="gsum">{sum}</span> : null}
      </button>
      {!folded && <div className="gbody" id={`gb-${id}`}>{children}</div>}
    </div>
  )
}

export function NavLink({ label, icon, active, onClick, count, badge, title }: {
  label: string
  icon: React.ReactNode
  active: boolean
  onClick: () => void
  /** a quiet number (how many there are) */
  count?: number | null
  /** a red number: things that wait on you */
  badge?: number
  title?: string
}) {
  return (
    <button type="button" className={`nlink${active ? ' on' : ''}`} aria-current={active ? 'page' : undefined} title={title ?? label}
      data-nav={label} onClick={onClick}>
      <span className="nl-ico" aria-hidden="true">{icon}</span>
      <span className="nl-t">{label}</span>
      {badge ? <span className="nbadge" aria-label={`${badge} waiting on you`}>{badge}</span>
        : count != null ? <span className="ncount">{count}</span> : null}
    </button>
  )
}

export function AskButton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" className="nask" onClick={onClick} title="Ask Pip, or go to a page, project or run (⌘K)">
      <span className="nask-ico" aria-hidden="true"><svg viewBox="0 0 24 24" width="15" height="15"><circle cx="11" cy="11" r="7" /><path d="M20 20l-4-4" /></svg></span>
      <span className="nask-t">Ask Pip or jump to…</span><kbd>⌘K</kbd>
    </button>
  )
}

/** How many things wait on you (decisions, alerts, skills to approve), and how much is in the Library, Skills and Notes. */
export interface NavCounts { waiting: number; library: number | null; skills: number | null; notes: number | null }

export function useNavCounts(): NavCounts {
  const [c, setC] = useState<NavCounts>({ waiting: 0, library: null, skills: null, notes: null })
  useEffect(() => {
    let live = true
    const waits = () => api.today.get().then((t) => live && setC((x) => ({ ...x, waiting: t.needs.length }))).catch(() => {})
    const rest = () => {
      api.library.get().then((l) => live && setC((x) => ({ ...x, library: l.papers.length }))).catch(() => {})
      api.skills.list().then((s) => live && setC((x) => ({ ...x, skills: s.filter((k) => k.approval !== 'pending' && k.approval !== 'rejected').length }))).catch(() => {})
      api.notebook.get().then((n) => live && setC((x) => ({
        ...x, notes: n.notes.length + n.clips + n.projects.reduce((k, p) => k + p.runs.length, 0),
      }))).catch(() => {})
    }
    waits(); rest()
    const id = window.setInterval(waits, 60000)
    window.addEventListener('aurora:needs-changed', waits)
    window.addEventListener('aurora:knowledge-changed', rest)
    return () => {
      live = false; window.clearInterval(id)
      window.removeEventListener('aurora:needs-changed', waits)
      window.removeEventListener('aurora:knowledge-changed', rest)
    }
  }, [])
  return c
}

export interface FootItem { label: string; onSelect: () => void; badge?: number; on?: boolean }

/** Settings & team: what used to sit in the bar (Settings, Team, Analytics, Help…), in one menu at the bottom. */
export function FootMenu({ items, account }: { items: FootItem[]; account: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc) }
  }, [open])
  const badge = items.reduce((k, i) => k + (i.badge || 0), 0)
  return (
    <div className="nfoot" ref={ref}>
      {account}
      <button type="button" className={`nfoot-btn${items.some((i) => i.on) ? ' on' : ''}`} aria-haspopup="menu" aria-expanded={open}
        onClick={() => setOpen(!open)} title="Settings, team, analytics and help">
        <span className="nl-t">Settings &amp; team</span>{badge > 0 && <span className="ncount dark">{badge}</span>}
      </button>
      {open && (
        <div className="nfoot-menu" role="menu">
          {items.map((i) => (
            <button key={i.label} role="menuitem" type="button" className={i.on ? 'on' : ''} onClick={() => { setOpen(false); i.onSelect() }}>
              <span>{i.label}</span>{i.badge ? <span className="ncount dark">{i.badge}</span> : null}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

const ico = (d: React.ReactNode) => <svg viewBox="0 0 24 24" width="16" height="16">{d}</svg>
export const NAV_ICONS = {
  brief: ico(<><path d="M5 4h11l3 3v13H5z" /><path d="M8 9h8M8 13h8M8 17h5" /></>),
  orchard: ico(<><circle cx="8" cy="9" r="4.5" /><path d="M8 13.5V21" /><circle cx="17" cy="8" r="3.5" /><path d="M17 11.5V21M3 21h18" /></>),
  fence: ico(<path d="M5 21V7l2-2.5L9 7v14M15 21V7l2-2.5L19 7v14M3 10.5h18M3 16h18" />),
  picks: ico(<><path d="M12 8C10 5.5 5 5.5 4.5 10C4 15 7 20 10 20.5C11 20.7 11.5 20 12 20S13 20.7 14 20.5C17 20 20 15 19.5 10C19 5.5 14 5.5 12 8Z" /><path d="M12 8C12 6 12.5 4.5 14 3" /></>),
  sources: ico(<><path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0" /><circle cx="16" cy="6" r="2" /><circle cx="10" cy="12" r="2" /><circle cx="18" cy="18" r="2" /></>),
  library: ico(<><path d="M4 19V5M8 19V5M12 19l3-14 4 1-3 14z" /><path d="M3 20h18" /></>),
  skills: ico(<><path d="M12 3l2.5 5 5.5.8-4 3.9.9 5.5L12 15.6 7.1 18.2l.9-5.5-4-3.9 5.5-.8z" /></>),
  notes: ico(<><path d="M6 3h9l4 4v14H6z" /><path d="M9 11h7M9 15h7M9 7h3" /></>),
  plus: ico(<><path d="M12 5v14M5 12h14" /></>),
  connectors: ico(<><path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 01-12 0z" /><path d="M12 17v4" /></>),
  environments: ico(<><rect x="3" y="4" width="18" height="6" rx="1.5" /><rect x="3" y="14" width="18" height="6" rx="1.5" /><path d="M7 7h.01M7 17h.01" /></>),
}
