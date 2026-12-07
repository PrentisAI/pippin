import { useCallback, useEffect, useRef, useState } from 'react'
import { api, describeError } from '../../api/client'
import { useAuth } from '../../auth'
import type { ChatApp, ConnectorRow, ConnectorsView, Following, KbStatus, ReachChannel, ReachStatus, SetupStatus, WriteLevel, WriteSettings } from '../../types'
import { ChatAppsSection } from '../ChatApps'
import { ZoteroDialog } from '../ZoteroDialog'
import { ago } from '../feed/common'
import { AgentReach } from '../feed/daily/AgentReach'
import { Rubric, useToast } from '../feed/daily/common'
import { followLabel } from '../feed/daily/Forums'
import { DeviceTokens, VaultSettings } from '../memory/MemoryView'
import { connectorsChanged, goBack, takeConnectorAsk, type ConnectorAsk } from './go'
import '../feed/daily/daily.css'
import './connectors.css'

/*
 * Connectors: everything Pippin connects to, set up in one place. Each row says what it lets Pip do, which parts of
 * Pippin use it, and its state; Connect and Manage open inline. Elsewhere you only use them: what to read is chosen
 * in Sources, Zotero imports happen in the Library, a report goes to Overleaf from the report.
 *
 * The list itself comes from the server (aurora/connectors.py). What each row can do here is in PANELS below:
 * adding a connector is one entry there and one in the server's REGISTRY.
 */

type Filter = 'all' | 'on' | 'off'
const LEVEL: [WriteLevel, string][] = [['off', 'Off'], ['ask', 'When I do it'], ['auto', 'Also on its own']]
const SITES = ['xiaohongshu', 'bilibili', 'youtube', 'reddit'] as const
/** the pages Connect may be pressed on, for "takes you back to …" */
const BACK_NAME: Record<string, string> = { memory: 'Notes', library: 'the Library', sources: 'Sources', feed: 'the Feed', 'feed-news': 'the News daily',
  'feed-papers': 'the Paper daily', brainstorm: 'Chat', chat: 'Chat', skills: 'Skills', brief: 'the Brief' }
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

/** What a panel gets: the row, the rest of the page's state, and ways to say it changed. */
interface Ctx {
  c: ConnectorRow
  view: ConnectorsView
  f: Following | null
  setF: (f: Following) => void
  /** ask the server again (fresh: past its short cache) */
  reload: (fresh?: boolean) => Promise<ConnectorsView | null>
  /** it is connected now: close the panel, say so, and do whatever waited on it */
  done: (said: string) => void
  say: (text: string) => void
}
interface Panel {
  /** what Connect (and Log in again) opens; without one, Connect shows the row's steps only */
  connect?: React.FC<Ctx>
  /** what Manage adds to the generic parts (last, reads, writes) */
  manage?: React.FC<Ctx>
  /** how Disconnect works: returns what to say */
  disconnect?: (x: Ctx) => Promise<string>
  /** what Disconnect means, in a line */
  stops?: string
  /** a "What Pip may read" checkbox changed (default: the feed account's switch, as in Sources) */
  setRead?: (x: Ctx, key: string, on: boolean) => Promise<void>
}

// ----------------------------------------------------------------------------------- the connectors' own parts

function Steps({ items }: { items: React.ReactNode[] }) {
  return <ol>{items.map((x, i) => <li key={i}>{x}</li>)}</ol>
}

function Busy({ label, busy, onClick, primary = true, disabled = false }: { label: string; busy?: string | false; onClick: () => void; primary?: boolean; disabled?: boolean }) {
  return <button className={`btn sm${primary ? ' primary' : ''}`} type="button" disabled={!!busy || disabled} onClick={onClick}>{busy || label}</button>
}

/** X: read by the browser extension in your own Chrome, where you are already logged in. */
function XConnect({ f, setF, done, view }: Ctx) {
  const [err, setErr] = useState('')
  const ext = view.connectors.find((c) => c.id === 'extension')
  return (
    <>
      <Steps items={[
        <>Install Pippin’s browser extension in Chrome{ext && ext.state !== 'on' ? ' (Browser extension, below)' : ''}.</>,
        'Stay logged in to X there, as you are now. Pip reads in a background tab, about once an hour while Chrome is open.']} />
      <div className="cn-btns"><Busy label="Connect X" onClick={async () => {
        if (!f) return
        try { setF(await api.feed.settings({ sources: [...new Set([...f.sources, 'x'])] })); done('X connected, read only.') }
        catch (e) { setErr(describeError(e)) }
      }} /></div>
      {err && <p className="err">{err}</p>}
    </>
  )
}

/** A site read through Agent Reach: add it there if needed, have you log in where it needs it, then read it. */
function SiteConnect({ c, setF, done, view }: Ctx) {
  const [reach, setReach] = useState<ReachStatus | null>(null)
  const [busy, setBusy] = useState('')
  const [step, setStep] = useState<{ text: string; sync: boolean } | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { api.reach.get().then(setReach).catch((e) => setErr(describeError(e))) }, [])
  const chan = (r: ReachStatus | null): ReachChannel | undefined => r?.channels.find((x) => x.channel === c.id)
  const turnOn = async () => { setF(await api.feed.settings({ accounts: { [c.id]: { on: true } } })); done(c.state === 'need' ? `${c.name} is back. Pip reads it again from the next round.` : `${c.name} connected, read only.`) }
  const go = async () => {
    setBusy(chan(reach)?.status === 'not_added' || !chan(reach) ? 'Setting it up… (about a minute)' : 'Connecting…'); setErr('')
    try {
      let r = reach
      if (!chan(r) || chan(r)!.status === 'not_added') {
        r = await api.reach.channel(c.id, true); setReach(r)
        for (let i = 0; i < 100 && chan(r)?.job === 'adding'; i++) { await sleep(3000); r = await api.reach.get(); setReach(r) }
        if (chan(r)?.job === 'failed') throw new Error(chan(r)!.job_error || `${c.name} could not be added`)
      }
      const ch = chan(r)
      if (ch?.login && ch.status !== 'ready') {
        const x = await api.reach.login(c.id); setReach(x.reach)
        setStep({ text: x.next, sync: x.sync })
        return
      }
      await turnOn()
    } catch (e) { setErr(describeError(e)) } finally { setBusy('') }
  }
  const loggedIn = async () => {
    setBusy('Checking…'); setErr('')
    try {
      if (step?.sync) setReach((await api.reach.login(c.id, true)).reach); else setReach(await api.reach.get())
      setStep(null)
      await turnOn()
    } catch (e) { setErr(describeError(e)) } finally { setBusy('') }
  }
  const ar = view.connectors.find((x) => x.id === 'agent_reach')
  if (reach && (!reach.installed || !reach.local)) {
    return (
      <p>{!reach.local ? `${c.name} is read through Agent Reach, which is not installed where Pippin runs. Whoever runs it can install it here, in Connectors.`
        : <>{c.name} is read through Agent Reach, a free open-source tool on this computer. Set it up first: <button className="linkish" type="button"
          onClick={() => { const el = document.getElementById('cn-agent_reach'); el?.scrollIntoView({ block: 'center' }); el?.querySelector<HTMLButtonElement>('.cn-acts button')?.click() }}>
          {ar?.state === 'off' ? 'Install Agent Reach' : 'Agent Reach'}</button>, then come back.</>}</p>
    )
  }
  const login = !!chan(reach)?.login || !!c.login
  return (
    <>
      {c.state !== 'need' && <Steps items={[
        `Pip adds ${c.name} to Agent Reach. The first time it takes about a minute.`,
        login ? `${c.name} needs someone logged in: log in once, yourself, in the window Pip opens. A second account works too.` : 'No login needed: Pip searches as a visitor.']} />}
      {step ? (
        <div className="cn-login" role="status">
          <span>{step.text || `A window opened on ${c.name}’s login page.`} Log in there yourself; Pippin never sees your password.</span>
          <div className="cn-btns"><Busy label="I’ve logged in" busy={busy} onClick={loggedIn} />
            <button className="qbtn" type="button" onClick={() => setStep(null)}>Cancel</button></div>
        </div>
      ) : (
        <div className="cn-btns"><Busy label={c.state === 'need' && /log in/i.test(c.need) ? 'Log in again' : `Connect ${c.name}`} busy={busy} disabled={!reach} onClick={go} /></div>
      )}
      {login && !step && <p className="beyond-note">Pippin never sees your password: you log in on the site’s own page, in a window Pip opens.</p>}
      {err && <p className="err">{err}</p>}
    </>
  )
}

function ReachConnect({ c, reload, done }: Ctx) {
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState(c.error || '')
  const [about, setAbout] = useState<{ homepage: string; note: string; local: boolean } | null>(null)
  useEffect(() => { api.reach.get().then((r) => setAbout({ homepage: r.homepage, note: r.note, local: r.local })).catch(() => {}) }, [])
  if (about && !about.local) return <p>Agent Reach is installed by whoever runs Pippin, on the machine it runs on.</p>
  const install = async () => {
    setBusy('Installing… (a minute or two)'); setErr('')
    try {
      await api.setup.installAgentReach()
      for (let i = 0; i < 100; i++) {
        await sleep(4000)
        const r = await api.reach.get()
        if (r.install === 'failed') throw new Error(r.install_error || 'It did not install.')
        if (r.installed && r.install !== 'running') { await reload(true); done('Agent Reach is installed. Connect the sites you want above.'); return }
      }
    } catch (e) { setErr(describeError(e)) } finally { setBusy('') }
  }
  return (
    <>
      <Steps items={['Pip installs it for you (and uv, if it is missing), pinned to a version it has tested. Nothing is installed until you click.',
        'Then connect the sites you want, above: each is added to it when you connect it.']} />
      <div className="cn-btns"><Busy label={c.job === 'failed' || err ? 'Try installing again' : 'Install Agent Reach'} busy={busy || (c.job === 'running' ? 'Installing…' : '')} onClick={install} />
        {about?.homepage && <a className="qbtn" href={about.homepage} target="_blank" rel="noreferrer">What it is</a>}</div>
      {about?.note && <p className="beyond-note">{about.note}</p>}
      {err && <pre className="ar-log">{err}</pre>}
    </>
  )
}

function NotionConnect({ done }: Ctx) {
  const [st, setSt] = useState<KbStatus | null>(null)
  const [token, setToken] = useState('')
  const [page, setPage] = useState('')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  useEffect(() => { api.reader.kb().then((s) => { setSt(s); setPage(s.notion_settings.page || '') }).catch(() => {}) }, [])
  const save = async () => {
    setBusy('Checking…'); setErr('')
    try { await api.reader.kbNotion({ token, page }); setToken(''); done('Notion connected. The pages you shared show up in Notes, and notes from Pippin go under the page you chose.') }
    catch (e) { setErr(describeError(e)) } finally { setBusy('') }
  }
  return (
    <>
      <Steps items={[<>At <a href="https://www.notion.so/my-integrations" target="_blank" rel="noreferrer">notion.so/my-integrations</a>, make an internal integration and paste its secret below. It stays on this machine.</>,
        'Share the pages Pip may read: on each page in Notion, ⋯ › Connections › add the integration. A lab notebook, meeting notes, a reading list. Pip sees nothing else.',
        'Make a page for notes from Pippin (or pick one), share it the same way, and paste its link below.']} />
      <label className="cn-field">Integration secret<input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)}
        placeholder={st?.notion_settings.token ? `kept (${st.notion_settings.hint}); paste a new one to replace it` : 'secret_… or ntn_…'} /></label>
      <label className="cn-field">Link of the page notes go under<input value={page} onChange={(e) => setPage(e.target.value)} placeholder="https://www.notion.so/…" /></label>
      <div className="cn-btns"><Busy label="Connect Notion" busy={busy} disabled={!page.trim() || (!token && !st?.notion_settings.token)} onClick={save} /></div>
      {err && <p className="err">{err}</p>}
    </>
  )
}

function ExtensionConnect({ c, reload }: Ctx) {
  const auth = useAuth()
  const [busy, setBusy] = useState('')
  const [said, setSaid] = useState('')
  return (
    <>
      <Steps items={[
        <>In Chrome, open <code>chrome://extensions</code> and turn on Developer mode.</>,
        c.folder ? <>Click <b>Load unpacked</b> and choose the folder <code>{c.folder}</code>.</> : <>Click <b>Load unpacked</b> and choose the <code>extension</code> folder of Pippin.</>,
        <>In its options, set this console’s address: <code>{window.location.origin}</code>{auth.accounts ? ', and a token (below).' : '. No token is needed without accounts.'}</>,
        'It checks in by itself within a few minutes. Pippin sees it here once it has.']} />
      {auth.accounts && <DeviceTokens />}
      <div className="cn-btns"><Busy label="Check again" primary={false} busy={busy} onClick={async () => {
        setBusy('Checking…'); const v = await reload(true); setBusy('')
        setSaid(v?.connectors.find((x) => x.id === 'extension')?.state === 'on' ? '' : 'Not seen yet. It checks in every few minutes while Chrome is open.')
      }} /></div>
      {said && <p className="beyond-note" role="status">{said}</p>}
    </>
  )
}

function OverleafConnect({ c, reload, done }: Ctx) {
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  return (
    <>
      {c.state !== 'on' && <Steps items={['In Overleaf, open Account settings › Git integration and create a token.',
        'Paste it here. It stays on this machine, encrypted; nobody can read it back.',
        'Then, from a run’s report, “Put into Overleaf…” asks only for the project’s address.']} />}
      <label className="cn-field">Overleaf Git token<input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)}
        placeholder={c.state === 'on' ? 'Paste a new token to replace it' : 'olp_…'} /></label>
      <div className="cn-btns"><Busy label={c.state === 'on' ? 'Replace the token' : 'Connect Overleaf'} busy={busy} disabled={token.trim().length < 8} onClick={async () => {
        setBusy('Saving…'); setErr('')
        try { await api.connectors.overleafToken(token.trim()); setToken(''); if (c.state === 'on') { await reload(true) } else done('Overleaf connected.') }
        catch (e) { setErr(describeError(e)) } finally { setBusy('') }
      }} /></div>
      {err && <p className="err">{err}</p>}
    </>
  )
}

function ChatConnect({ c, reload }: Ctx) {
  return <div className="cn-chat" onClick={() => { window.setTimeout(() => { reload(true).then(() => connectorsChanged()) }, 1500) }}><ChatAppsSection only={c.id as ChatApp} /></div>
}

function KeyConnect({ c, view, reload, done }: Ctx) {
  const auth = useAuth()
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const own = auth.accounts
  return (
    <>
      {c.state !== 'on' && <Steps items={[<>Create a key at <a href="https://openrouter.ai/keys" target="_blank" rel="noreferrer">openrouter.ai › Keys</a>.</>,
        own ? 'Paste it here. Only your runs and conversations use it; nobody can read it back, admins included.' : 'Paste it here. It stays on this machine.']} />}
      {!own && view.env_key && <p className="beyond-note">This console also has a key from its environment (OPENROUTER_API_KEY).</p>}
      <label className="cn-field">OpenRouter key<input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)}
        placeholder={c.state === 'on' ? 'Paste a new key to replace it' : 'sk-or-…'} /></label>
      <div className="cn-btns"><Busy label={c.state === 'on' ? 'Replace the key' : 'Save the key'} busy={busy} disabled={key.trim().length < 20} onClick={async () => {
        setBusy('Checking…'); setErr('')
        try {
          if (own) await api.me.setKey('openrouter', key.trim()); else await api.setup.setKey(key.trim())
          setKey('')
          if (c.state === 'on') await reload(true); else done('OpenRouter key saved. Pip can think again.')
        } catch (e) { setErr(describeError(e)) } finally { setBusy('') }
      }} /></div>
      {err && <p className="err">{err}</p>}
    </>
  )
}

function SshConnect({ c, done, reload }: Ctx) {
  const [host, setHost] = useState(c.host || '')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  return (
    <>
      {c.state !== 'on' && <Steps items={['Use a host you already reach with ssh from this machine (a name from your SSH config works).',
        'Pip logs in with your existing key; it never asks for a password.']} />}
      <label className="cn-field">SSH host<input value={host} onChange={(e) => setHost(e.target.value)} placeholder="gpu-box or user@host" /></label>
      <div className="cn-btns"><Busy label={c.state === 'on' ? 'Save' : 'Connect'} busy={busy} disabled={!host.trim() || host.trim() === c.host && c.state === 'on'} onClick={async () => {
        setBusy('Saving…'); setErr('')
        try {
          await api.settings.update({ 'compute.ssh.enabled': true, 'compute.ssh.host': host.trim() })
          if (c.state === 'on') await reload(true); else done(`Jobs may run on ${host.trim()}.`)
        } catch (e) { setErr(describeError(e)) } finally { setBusy('') }
      }} />
        <button className="qbtn" type="button" onClick={() => window.dispatchEvent(new CustomEvent('aurora:open-panel', { detail: 'settings' }))}>Ports, folders and GPUs: Settings › Compute</button></div>
      {err && <p className="err">{err}</p>}
    </>
  )
}

function ClaudeConnect({ c, reload, done }: Ctx) {
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState(c.error || '')
  return (
    <>
      <Steps items={['Pip installs Claude Code for you, with its official installer. Nothing is installed until you click.']} />
      <div className="cn-btns"><Busy label={err ? 'Try again' : 'Install it for me'} busy={busy || (c.job === 'running' ? 'Installing… (about a minute)' : '')} onClick={async () => {
        setBusy('Installing… (about a minute)'); setErr('')
        try {
          await api.setup.installClaude()
          for (let i = 0; i < 60; i++) {
            await sleep(4000)
            const v = await reload(true), x = v?.connectors.find((r) => r.id === 'claude')
            if (x?.state === 'on') { done('Claude Code is installed.'); return }
            if (x?.job === 'failed') throw new Error(x.error || 'It did not install.')
          }
        } catch (e) { setErr(describeError(e)) } finally { setBusy('') }
      }} /></div>
      {err && <p className="err">{err}</p>}
    </>
  )
}

function DockerConnect({ reload, done }: Ctx) {
  const [s, setS] = useState<SetupStatus | null>(null)
  const [path, setPath] = useState('')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  useEffect(() => { api.setup.get().then(setS).catch(() => {}) }, [])
  const d = s?.checks.find((x) => x.key === 'docker')
  const after = async (what: () => Promise<SetupStatus | unknown>, label: string) => {
    setBusy(label); setErr('')
    try {
      await what()
      const st = await api.setup.get(); setS(st)
      const v = await reload(true)
      if (v?.connectors.find((x) => x.id === 'docker')?.state === 'on') done('Docker answers. Each run gets its own container.')
    } catch (e) { setErr(describeError(e)) } finally { setBusy('') }
  }
  return (
    <>
      {d?.fix && <p>{d.fix}</p>}
      <div className="cn-btns">
        {d?.action === 'start' && <Busy label="Start Docker for me" busy={busy === 'start' && 'Starting…'} onClick={() => after(() => api.setup.startDocker(), 'start')} />}
        {d?.action === 'link' && d.link_dir !== '/usr/local/bin' && <Busy label="Link it for me" busy={busy === 'link' && 'Linking…'} onClick={() => after(() => api.setup.linkDocker(), 'link')} />}
        {(d?.action === 'download' || (d && !d.action)) && <a className="btn sm primary" href="https://www.docker.com/products/docker-desktop/" target="_blank" rel="noreferrer">Download Docker Desktop</a>}
        <Busy label="Check again" primary={false} busy={busy === 'check' && 'Checking…'} onClick={() => after(async () => {}, 'check')} />
      </div>
      {(d?.action === 'download' || (d && !d.action)) && (
        <label className="cn-field">Installed already? Where its command is
          <span className="cn-inline"><input value={path} onChange={(e) => setPath(e.target.value)} placeholder="e.g. ~/.docker/bin/docker" />
            <button className="btn sm" type="button" disabled={!path.trim() || !!busy} onClick={() => after(() => api.setup.dockerPath(path.trim()), 'path')}>Use this</button></span></label>
      )}
      {err && <p className="err">{err}</p>}
    </>
  )
}

const PANELS: Record<string, Panel> = {
  x: { connect: XConnect, stops: 'Pip stops reading X. The extension stays installed.',
    disconnect: async ({ f, setF }) => { if (f) setF(await api.feed.settings({ sources: f.sources.filter((s) => s !== 'x') })); return 'X disconnected. Nothing was deleted.' } },
  ...Object.fromEntries(SITES.map((s) => [s, {
    connect: SiteConnect, stops: 'Pip stops reading it. Agent Reach keeps the site and any login, so connecting again is quick.',
    disconnect: async ({ c, setF }: Ctx) => { setF(await api.feed.settings({ accounts: { [s]: { on: false } } })); return `${c.name} disconnected. Nothing was deleted.` },
  } satisfies Panel])),
  agent_reach: { connect: ReachConnect, manage: () => <AgentReach bare /> },
  zotero: { connect: ({ reload }) => <ZoteroDialog inline onClose={() => {}} onChanged={() => { reload(true).then(() => connectorsChanged()) }} />,
    manage: ({ reload }) => <ZoteroDialog inline onClose={() => {}} onChanged={() => { reload(true).then(() => connectorsChanged()) }} /> },
  obsidian: { connect: ({ reload }) => <VaultSettings onChanged={() => { reload(true).then(() => connectorsChanged()) }} />,
    manage: ({ reload }) => <VaultSettings onChanged={() => { reload(true).then(() => connectorsChanged()) }} /> },
  notion: { connect: NotionConnect, stops: 'Pip forgets the secret and the page, and the pages you shared go from Notes. Pages already sent stay in Notion.',
    disconnect: async () => { await api.reader.kbNotionOff(); return 'Notion disconnected. Nothing in Notion was deleted.' },
    setRead: async ({ reload }, _key, on) => { await api.connectors.notionReads(on); await reload(true); connectorsChanged() } },
  extension: { connect: ExtensionConnect, manage: () => {
    const auth = useAuth()
    return <>{auth.accounts && <DeviceTokens />}<p className="beyond-note">To remove it, remove it in <code>chrome://extensions</code>.</p></>
  } },
  overleaf: { connect: OverleafConnect, manage: OverleafConnect, stops: 'Pip forgets the token. Projects already pushed stay as they are.',
    disconnect: async () => { await api.connectors.removeOverleafToken(); return 'Overleaf disconnected. The token is gone from this machine.' } },
  ...Object.fromEntries((['feishu', 'wecom', 'slack', 'whatsapp'] as const).map((a) => [a, { connect: ChatConnect, manage: ChatConnect } satisfies Panel])),
  openrouter: { connect: KeyConnect, manage: KeyConnect },
  ssh: { connect: SshConnect, manage: SshConnect, stops: 'Jobs run on this machine again. The host stays in Settings for next time.',
    disconnect: async () => { await api.settings.update({ 'compute.ssh.enabled': false }); return 'The GPU machine is off. Jobs run here.' } },
  claude: { connect: ClaudeConnect },
  docker: { connect: DockerConnect },
}

// ----------------------------------------------------------------------------------- the generic parts of Manage

function Reads(x: Ctx) {
  const { c, setF, say } = x
  const set = PANELS[c.id]?.setRead
  if (!c.reads?.length) return null
  return (
    <>
      <h4>What Pip may read</h4>
      <div className="cn-reads">{c.reads.map((r) => (
        <label key={r.key} className="check"><input type="checkbox" checked={r.on} onChange={async () => {
          try {
            if (set) await set(x, r.key, !r.on)
            else setF(await api.feed.settings({ accounts: { [c.id]: { [r.key]: !r.on } } }))
            say(`${c.name}: ${r.on ? 'stopped reading' : 'reading'} ${r.label.toLowerCase()}`)
          }
          catch (e) { say(describeError(e)) }
        }} /> {r.label}</label>
      ))}</div>
      {c.group === 'read' && <p className="beyond-note">Read only. Pip never posts, likes, follows, comments or messages here.</p>}
    </>
  )
}

function Writes({ c, w, setW, say }: { c: ConnectorRow; w: WriteSettings | null; setW: (w: WriteSettings) => void; say: (t: string) => void }) {
  if (!c.writes.length || !w) return null
  const mine = c.writes.filter((k) => w.writes[k])
  const log = w.log.filter((l) => mine.includes(l.write)).slice(0, 4)
  return (
    <>
      <h4>What Pip may write here</h4>
      <p className="beyond-note">Off: it offers what it would write, for you to copy. When I do it: only when you click or say it. Also on its own: a sync may write too. Every write is logged and can be undone.</p>
      {mine.map((k) => (
        <div key={k} className="cn-write"><span>{w.writes[k].label}</span>
          <div className="seg wrap" role="group" aria-label={w.writes[k].label}>{LEVEL.filter(([lv]) => w.options.includes(lv)).map(([lv, t]) => (
            <button key={lv} type="button" aria-pressed={w.levels[k] === lv} onClick={async () => {
              try { setW(await api.me.setWrites({ [k]: lv })); say(`${c.name} · ${w.writes[k].label}: ${t}`) } catch (e) { say(describeError(e)) }
            }}>{t}</button>))}</div></div>
      ))}
      {log.length > 0 && <div className="cn-log">{log.map((l) => (
        <div key={l.log_id}><span>{w.writes[l.write]?.label ?? l.write} · {ago(l.created_at)}{l.undone_at ? ' · undone' : ''}</span>
          {!l.undone_at && <button className="qbtn" type="button" onClick={async () => {
            try { const r = await api.me.undoWrite(l.log_id); if (!r.undone) say(r.how ?? 'Undo it where it was made.'); setW(await api.me.writes()) } catch (e) { say(describeError(e)) }
          }}>Undo</button>}</div>))}</div>}
    </>
  )
}

// ----------------------------------------------------------------------------------- the page

export function ConnectorsPage() {
  const [view, setView] = useState<ConnectorsView | null>(null)
  const [w, setW] = useState<WriteSettings | null>(null)
  const [f, setF] = useState<Following | null>(null)
  const [error, setError] = useState('')
  const [filter, setFilter] = useState<Filter>('all')
  const [open, setOpen] = useState('')
  const [confirm, setConfirm] = useState('')
  const [ask, setAsk] = useState<ConnectorAsk | null>(null)
  const [toast, toastNode] = useToast()
  const scrollTo = useRef('')
  const backFrom = useRef<string | null>(null)

  const reload = useCallback(async (fresh = false) => {
    try { const v = await api.connectors.list(fresh); setView(v); return v } catch (e) { setError(describeError(e)); return null }
  }, [])
  useEffect(() => {
    reload()
    api.me.writes().then(setW).catch(() => {})
    api.feed.following().then(setF).catch(() => {})
  }, [reload])
  // opened from somewhere else (a flag in Sources, Zotero in the Library, …): open that row
  useEffect(() => {
    const take = () => {
      const a = takeConnectorAsk()
      if (!a) return
      setFilter('all'); setConfirm('')
      if (a.id) { setOpen(a.id); scrollTo.current = a.id }
      backFrom.current = null
      setAsk(a.follow || (a.back && a.id) ? a : null)
    }
    take()
    const on = (e: Event) => { if ((e as CustomEvent).detail === 'connectors') window.setTimeout(take, 0) }
    window.addEventListener('aurora:open-page', on)
    return () => window.removeEventListener('aurora:open-page', on)
  }, [])
  useEffect(() => {
    if (!view || !scrollTo.current) return
    const el = document.getElementById(`cn-${scrollTo.current}`)
    scrollTo.current = ''
    el?.scrollIntoView({ block: 'center' })
  }, [view, open])

  const say = useCallback((text: string) => toast({ text }), [toast])
  const changed = useCallback(async () => { await reload(true); connectorsChanged() }, [reload])
  const setFollowing = useCallback((x: Following) => { setF(x); changed() }, [changed])

  /** a connector is connected now: what waited on it happens, or we just say so */
  const done = (c: ConnectorRow) => async (said: string) => {
    setOpen('')
    await changed()
    if (ask?.follow && ask.id === c.id && f) {
      const fl = ask.follow
      setAsk(null)
      try {
        await api.feed.settings({ reach: [...(f.reach ?? []), fl], sources: [...new Set([...f.sources, 'forums'])] })
        sessionStorage.setItem('pippin.sources.said', `${c.name} connected. Following ${followLabel(fl)}.`)
        window.dispatchEvent(new CustomEvent('aurora:open-page', { detail: 'sources' }))
        return
      } catch (e) { setError(describeError(e)) }
    }
    if (ask?.back && ask.id === c.id) { setAsk(null); goBack(ask.back, said); return }
    say(said)
  }
  // connected from a panel that does not say so itself (Zotero, Obsidian): back where Connect was pressed too
  useEffect(() => {
    if (!ask?.back || ask.follow || !view) return
    const r = view.connectors.find((x) => x.id === ask.id)
    if (!r) return
    if (backFrom.current === null) { backFrom.current = r.state; return }
    if (r.state === 'on' && backFrom.current !== 'on') { setAsk(null); goBack(ask.back, `${r.name} connected.`) }
  }, [view, ask])

  if (!view) return (
    <div className="fp cx"><div className="fp-page"><div className="crumbs">Connectors</div>
      <div className="paper-col wide">{error ? <p className="err">{error}</p> : <p className="loading">Looking at what Pippin is connected to…</p>}</div></div></div>
  )

  const rows = view.connectors
  const on = rows.filter((c) => c.state === 'on').length
  const needs = rows.filter((c) => c.state === 'need')
  const keep = (c: ConnectorRow) => filter === 'all' || (filter === 'on' ? c.state !== 'off' : c.state === 'off')
  const top = filter !== 'off' ? needs : []
  const pendingName = ask?.follow ? followLabel(ask.follow) : ''

  const row = (c: ConnectorRow) => {
    const isOpen = open === c.id
    const p = PANELS[c.id] ?? {}
    const ctx: Ctx = { c, view, f, setF: setFollowing, reload, done: done(c), say }
    const pill = c.state === 'on' ? <span className="pill ok">Connected</span> : c.state === 'need' ? <span className="pill decide">Needs you</span> : <span className="cn-off">Not connected</span>
    const label = isOpen ? 'Close' : c.state === 'on' ? 'Manage' : c.state === 'need' ? (/log in/i.test(c.need) ? 'Log in again' : 'Fix it') : 'Connect'
    const Connect = p.connect, Manage = p.manage
    return (
      <div key={c.id} id={`cn-${c.id}`} className={`cn-row${c.state === 'off' ? ' off' : ''}${c.state === 'need' ? ' need' : ''}`}>
        <span className="cn-mark" aria-hidden="true">{c.mark}</span>
        <div className="cn-main"><b>{c.name}</b><span className="cn-via">{c.via}</span><p>{c.what}</p>
          {c.state === 'need' && !isOpen && <p className="cn-need">{c.need}</p>}
          <div className="cn-used">Used by {c.used.map((u) => <span key={u} className="cn-chip">{u}</span>)}</div></div>
        <div className="cn-st">{pill}</div>
        <div className="cn-acts"><button className={`btn sm${c.state === 'need' && !isOpen ? ' primary' : ''}`} type="button" aria-expanded={isOpen}
          onClick={() => { setOpen(isOpen ? '' : c.id); setConfirm('') }}>{label}</button></div>
        {isOpen && (
          <div className="cn-panel">
            {confirm === c.id && p.disconnect ? (
              <>
                <p>Disconnect {c.name}? {p.stops ?? 'Pip stops using it.'} Nothing already in Pippin is deleted, and you can connect it again any time.</p>
                <div className="cn-btns"><button className="btn sm" type="button" onClick={async () => {
                  try { const s = await p.disconnect!(ctx); setConfirm(''); setOpen(''); await changed(); say(s) } catch (e) { say(describeError(e)) }
                }}>Disconnect</button><button className="qbtn" type="button" onClick={() => setConfirm('')}>Keep it</button></div>
              </>
            ) : c.state === 'on' ? (
              <>
                {c.last && <p>{c.last}{c.at ? ` · ${ago(c.at)}` : ''}</p>}
                <Reads {...ctx} />
                <Writes c={c} w={w} setW={setW} say={say} />
                {Manage && <Manage {...ctx} />}
                {p.disconnect && <div className="cn-btns"><button className="qbtn" type="button" onClick={() => setConfirm(c.id)}>Disconnect</button></div>}
              </>
            ) : (
              <>
                {c.state === 'need' && <p className="cn-need">{c.need}</p>}
                {ask?.follow && ask.id === c.id && <p className="beyond-note">Once it’s connected, Pip follows {pendingName} and takes you back to Sources.</p>}
                {!ask?.follow && ask?.back && ask.id === c.id && <p className="beyond-note">Once it’s connected, Pip takes you back to {ask.backName ?? BACK_NAME[ask.back] ?? 'where you were'}.</p>}
                {Connect ? <Connect {...ctx} /> : <p>{c.what}</p>}
                {c.state === 'need' && <Writes c={c} w={w} setW={setW} say={say} />}
                {c.state === 'need' && p.disconnect && <div className="cn-btns"><button className="qbtn" type="button" onClick={() => setConfirm(c.id)}>Disconnect</button></div>}
              </>
            )}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="fp cx">
      <div className="fp-page">
        <div className="crumbs">Connectors</div>
        <div className="paper-col wide">
          <header className="hub-head">
            <div><h1>Connectors</h1>
              <p className="sub">Everything Pippin connects to, set up in one place. Elsewhere you only use them: what to read is in{' '}
                <button className="linkish" type="button" onClick={() => window.dispatchEvent(new CustomEvent('aurora:open-page', { detail: 'sources' }))}>Sources</button>.</p>
              <p className="cn-sum">{on} connected{needs.length ? <> · <b className="cn-red">{needs.length} need{needs.length === 1 ? 's' : ''} you</b></> : ''} · {rows.length - on - needs.length} more you can add</p></div>
            <div className="seg" role="group" aria-label="Show">{([['all', 'All'], ['on', 'Connected'], ['off', 'Not connected']] as const).map(([k, t]) => (
              <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}>{t}</button>))}</div>
          </header>
          {error && <p className="err">{error}</p>}
          <div className="cn-promise" role="note">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></svg>
            <div><b>Pip only reads, unless you say otherwise.</b> Writing is off or asks first, per connector. You log in on each site’s own page; Pippin never sees your passwords. Keys and tokens stay on {view.local ? 'this computer' : 'the machine Pippin runs on'}.</div>
          </div>
          {top.length > 0 && <section className="srcsec" aria-label="Needs you"><Rubric label="Needs you" tone="decide" />{top.map(row)}</section>}
          {view.groups.map((g) => {
            const list = rows.filter((c) => c.group === g.id && keep(c) && !top.includes(c))
            return list.length ? (
              <section key={g.id} className="srcsec" aria-label={g.title}><Rubric label={g.title} /><p className="cn-gnote">{g.note}</p>{list.map(row)}</section>
            ) : null
          })}
        </div>
      </div>
      {toastNode}
    </div>
  )
}
