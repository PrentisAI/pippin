import { useEffect, useRef, useState } from 'react'
import { useAuth } from '../auth'
import { goConnector } from './connectors/go'

function initials(name: string): string {
  return name.split(/\s+/).filter(Boolean).map((x) => x[0]).join('').slice(0, 2).toUpperCase() || 'Y'
}

/** The account button at the bottom of the sidebar: who you are, sign out. Keys and what Pippin may write are in Connectors. */
export function AccountButton({ onOpenTeam }: { onOpenTeam: () => void }) {
  const auth = useAuth()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
  }, [open])

  return (
    <div className="account" ref={ref}>
      <button className="ab-btn account-btn" title={auth.accounts ? auth.user.name : 'Account'} aria-haspopup="menu" aria-expanded={open}
        onClick={() => setOpen(!open)}>{auth.accounts ? initials(auth.user.name) : 'Y'}</button>
      {open && (
        <div className="account-menu" role="menu">
          {auth.accounts ? (
            <div className="account-who"><b>{auth.user.name}</b><span>{auth.user.email}</span><span>{auth.team} · {auth.user.team_role}</span></div>
          ) : (
            <div className="account-who"><b>Single-user console</b><span>No accounts: nothing asks for a sign-in.</span></div>
          )}
          <button role="menuitem" onClick={() => { setOpen(false); goConnector() }}>Keys and connections</button>
          <button role="menuitem" onClick={() => { setOpen(false); onOpenTeam() }}>{auth.accounts ? `Team: ${auth.team}` : 'Working with others'}</button>
          {auth.accounts && <button role="menuitem" onClick={() => auth.signOut()}>Sign out</button>}
        </div>
      )}
    </div>
  )
}
