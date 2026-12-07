import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import type { ReachFollow } from '../../types'

/* Going to a connector's row from wherever it is used, and what to do once it is connected. */

const KEY = 'pippin.connector'
const SAID = 'pippin.connector.said'
export interface ConnectorAsk {
  id: string
  /** once connected: follow this forum in Sources, then go back there */
  follow?: ReachFollow
  /** once connected: go back to this page (where Connect was pressed) */
  back?: string
  /** that page's name, for "takes you back to …" */
  backName?: string
}

/** The page open now (Home tells): where Connect was pressed, to go back to once connected. */
let current = ''
export function setCurrentPage(p: string | null) { current = p ?? '' }

/** Open Connectors at a connector's row (open), or at the top. Once it is connected, you are taken back to the page
 *  you came from (when it is one of the main pages). */
export function goConnector(id = '', then: Omit<ConnectorAsk, 'id'> = {}) {
  const back = then.back ?? (current && current !== 'connectors' ? current : undefined)
  try { sessionStorage.setItem(KEY, JSON.stringify({ id, back, ...then })) } catch { /* private window */ }
  window.dispatchEvent(new CustomEvent('aurora:open-page', { detail: 'connectors' }))
}

/** Back where Connect was pressed, with what to say there (taken once, by that page). */
export function goBack(page: string, said: string) {
  try { sessionStorage.setItem(SAID, JSON.stringify({ page, said })) } catch { /* private window */ }
  window.dispatchEvent(new CustomEvent('aurora:open-page', { detail: page }))
}
export function takeConnectorSaid(page: string): string {
  try {
    const v = JSON.parse(sessionStorage.getItem(SAID) || 'null') as { page: string; said: string } | null
    if (!v || v.page !== page) return ''
    sessionStorage.removeItem(SAID)
    return v.said
  } catch { return '' }
}

/** What the page was asked to open (once). */
export function takeConnectorAsk(): ConnectorAsk | null {
  try {
    const v = JSON.parse(sessionStorage.getItem(KEY) || 'null') as ConnectorAsk | null
    sessionStorage.removeItem(KEY)
    return v
  } catch { return null }
}

/** A connector changed: the sidebar's count asks again. */
export function connectorsChanged() {
  window.dispatchEvent(new CustomEvent('aurora:connectors-changed'))
}

/** How many connectors wait on you (the sidebar's red count): asked on load, every five minutes, and on a change. */
export function useConnectorNeeds(): number {
  const [n, setN] = useState(0)
  useEffect(() => {
    let live = true
    const ask = () => { api.connectors.list().then((v) => { if (live) setN(v.needs) }).catch(() => {}) }
    ask()
    const t = window.setInterval(ask, 5 * 60 * 1000)
    window.addEventListener('aurora:connectors-changed', ask)
    return () => { live = false; window.clearInterval(t); window.removeEventListener('aurora:connectors-changed', ask) }
  }, [])
  return n
}
