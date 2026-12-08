import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity, AlertTriangle, ArrowDownRight, ArrowRight, Bell, Check,
  CheckCheck, ChevronDown, CircleHelp, Clock3, Command, Crosshair,
  ExternalLink, FileText, Flame, Headphones, MapPin, Menu, MessageSquare,
  MoreHorizontal, Navigation, Radio, RefreshCw, Route, Shield, ShieldCheck,
  Siren, TrafficCone, Users, Volume2, X,
} from 'lucide-react'

type Trace = { id: string; agent: string; kind: string; input: string; output: string; observation: string; state: string; at: string }
type Incident = { id: string; title: string; location: string; description: string; severity: string; status: string; created_at: string; lat?: number; lng?: number; trace: Trace[]; routes?: any[]; alert_state?: string; mode?: string }
type Health = { mode: string; hosted?: boolean; hosted_ai_policy?: string; services: Record<string, boolean>; status: Record<string, string> }
const API = import.meta.env.VITE_API_BASE ?? (import.meta.env.DEV ? 'http://localhost:8000' : '')

const agentMeta = [
  ['01', 'Accident Report Analyzer', 'Extracts event facts from a public report'],
  ['02', 'Verification Assistant', 'Checks evidence and authorization state'],
  ['03', 'Traffic Impact Analyzer', 'Estimates impact from verified inputs'],
  ['04', 'Alternative Route Planner', 'Requests routes from Google Routes'],
  ['05', 'Alert Coordinator', 'Drafts messages for review'],
  ['06', 'Incident Resolution Agent', 'Closes only after resolution evidence'],
]

function timeLabel(value?: string) {
  if (!value) return 'Just now'
  return new Intl.DateTimeFormat('en', { hour: '2-digit', minute: '2-digit' }).format(new Date(value))
}

function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const [showReport, setShowReport] = useState(false)
  const [report, setReport] = useState({ title: '', location: '', description: '', lat: '17.3850', lng: '78.4867', destination_lat: '', destination_lng: '' })
  const [toast, setToast] = useState('')
  const [authToken, setAuthToken] = useState('')
  const [confirmReportedPin, setConfirmReportedPin] = useState(false)
  const [mapImageError, setMapImageError] = useState(false)
  const menuButtonRef = useRef<HTMLButtonElement>(null)

  const load = async () => {
    try {
      const [h, i] = await Promise.all([fetch(`${API}/api/health`), fetch(`${API}/api/incidents`)] )
      if (!h.ok || !i.ok) throw new Error('RoadGuard API is not responding')
      const [hv, iv] = await Promise.all([h.json(), i.json()])
      setHealth(hv); setIncidents(iv.incidents || [])
      setSelectedId(current => current || iv.incidents?.[0]?.id || '')
      setError('')
    } catch (e) { setError(e instanceof Error ? e.message : 'API unavailable') }
  }
  useEffect(() => { void load(); const timer = setInterval(load, 12000); return () => clearInterval(timer) }, [])
  useEffect(() => {
    if (!menuOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setMenuOpen(false)
      window.setTimeout(() => menuButtonRef.current?.focus(), 50)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [menuOpen])

  const selected = incidents.find(item => item.id === selectedId) || incidents[0]
  useEffect(() => { setMapImageError(false) }, [selectedId])
  useEffect(() => { setConfirmReportedPin(false) }, [selectedId])
  const ordered = useMemo(() => selected?.trace || [], [selected])
  const notify = (message: string) => { setToast(message); setTimeout(() => setToast(''), 3600) }
  const openMenu = () => {
    setMenuOpen(true)
    window.setTimeout(() => {
      if (document.querySelector('#operator-navigation')?.classList.contains('sidebar-open')) {
        document.querySelector<HTMLButtonElement>('#operator-navigation .nav-item')?.focus()
      }
    }, 50)
  }
  const closeMenu = () => { setMenuOpen(false); window.setTimeout(() => menuButtonRef.current?.focus(), 0) }
  const openReport = () => {
    if (health?.hosted) { notify('Hosted intake is disabled. Use the built-in synthetic demo only.'); return }
    setShowReport(true)
  }

  const post = async (path: string, body: unknown = {}, token = '') => {
    const response = await fetch(`${API}${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify(body) })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || `Request failed (${response.status})`)
    return result
  }
  const runDemo = async () => {
    setBusy(true); setError('')
    try { const result = await post('/api/demo/run', {}); await load(); setSelectedId(result.incident.id); notify('Synthetic incident workflow completed. No external alert was sent.') }
    catch (e) { setError(e instanceof Error ? e.message : 'Demo workflow failed') }
    finally { setBusy(false) }
  }
  const submitReport = async (event: React.FormEvent) => {
    event.preventDefault(); setBusy(true); setError('')
    if (health?.hosted) { setBusy(false); setError('Hosted report intake is disabled. Use the built-in synthetic demo only.'); return }
    try {
      const result = await post('/api/reports', { ...report, lat: Number(report.lat), lng: Number(report.lng), destination_lat: report.destination_lat ? Number(report.destination_lat) : null, destination_lng: report.destination_lng ? Number(report.destination_lng) : null })
      await load(); setSelectedId(result.incident.id); setShowReport(false); notify(result.duplicate ? 'Exact duplicate matched; existing incident reused and not counted as corroboration.' : 'Report saved; analysis started.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Report could not be submitted') }
    finally { setBusy(false) }
  }
  const verify = async () => {
    if (!selected) return
    setBusy(true); setError('')
    try { await post(`/api/incidents/${selected.id}/verify`, { confirm_reported_pin: confirmReportedPin }, authToken); await load(); notify('Verification recorded by the authorized endpoint.') }
    catch (e) { setError(e instanceof Error ? e.message : 'Verification unavailable') }
    finally { setBusy(false) }
  }
  const approve = async () => {
    if (!selected) return
    setBusy(true); setError('')
    try { await post(`/api/incidents/${selected.id}/approve-alerts`, { approved: true }, authToken); await load(); notify('Human approval recorded. Channels remain simulations; nothing was published.') }
    catch (e) { setError(e instanceof Error ? e.message : 'Approval could not be recorded') }
    finally { setBusy(false) }
  }
  const resolve = async () => {
    if (!selected) return
    setBusy(true); setError('')
    try { await post(`/api/incidents/${selected.id}/resolve`, { resolution_note: 'Synthetic incident resolved for demo.' }, authToken); await load(); notify('Resolution recorded in the local incident log.') }
    catch (e) { setError(e instanceof Error ? e.message : 'Resolution unavailable') }
    finally { setBusy(false) }
  }

  return <div className="app-shell">
    <aside id="operator-navigation" className={`sidebar ${menuOpen ? 'sidebar-open' : ''}`}>
      <div className="brand"><div className="brand-icon"><ShieldCheck size={19}/></div><div><b>ROADGUARD</b><span>AI INCIDENT COMMAND</span></div><button className="icon-btn mobile-close" aria-label="Close navigation menu" onClick={closeMenu}><X size={18}/></button></div>
      <div className="workspace"><div className="workspace-avatar">HY</div><div><b>Hyderabad Control</b><span>Operations workspace</span></div><ChevronDown size={15}/></div>
      <div className="nav-label">COMMAND</div>
      <nav className="nav-list">
        <button className="nav-item active"><Activity size={17}/>Live overview<span className="nav-count">01</span></button>
        <button className="nav-item" onClick={openReport}><FileText size={17}/>Incident reports</button>
        <button className="nav-item" onClick={() => notify('Alert drafts are scoped to each incident below.')}><Bell size={17}/>Alert approvals{selected?.alert_state === 'pending' && <i/>}</button>
        <button className="nav-item" onClick={() => document.getElementById('agent-team')?.scrollIntoView({ behavior: 'smooth' })}><Users size={17}/>Agent team</button>
      </nav>
      <div className="sidebar-bottom">
        <div className="on-call"><div className="on-call-title"><span className="pulse-dot"/> RESPONSE TEAM <span>● 3</span></div><div className="avatars"><span>AS</span><span>RK</span><span>+1</span><small>Traffic desk on call</small></div></div>
        <button className="nav-item"><CircleHelp size={17}/>Help & guidance</button>
        <div className="user-card"><div className="user-avatar">OP</div><div><b>Operations Desk</b><span>Standard access</span></div><MoreHorizontal size={18}/></div>
      </div>
    </aside>
    {menuOpen && <button className="mobile-scrim" aria-label="Close menu" tabIndex={-1} onClick={closeMenu} />}
    <main className="main-content">
      <header className="topbar"><div className="crumb"><button ref={menuButtonRef} className="icon-btn menu-toggle" aria-label="Open navigation menu" aria-expanded={menuOpen} aria-controls="operator-navigation" onClick={openMenu}><Menu size={19}/></button><span>Operations</span><span className="slash">/</span><b>{health?.hosted ? 'Synthetic demo' : 'Local overview'}</b></div><div className="top-actions"><div className="system-status"><span className="pulse-dot"/> {health?.hosted ? 'HOSTED DEMO · STATUS ONLY' : health?.mode === 'live_credentials_configured' ? 'SERVICES CONFIGURED' : 'DEMO MODE · API ONLINE'}</div><button className="icon-btn notifications" onClick={() => notify('No new notifications')} aria-label="Notifications"><Bell size={18}/><i/></button><div className="top-avatar">OP</div></div></header>
      <section className="page-heading"><div><div className="eyebrow"><span className="live-indicator"/> {health?.mode === 'live_credentials_configured' ? 'CREDENTIALS CONFIGURED · CALLS UNVERIFIED' : 'DEMO MODE · SERVICES NOT CONFIGURED'} <span className="sep">·</span> SYNTHETIC DATA</div><h1>Incident command</h1><p>Coordinate response with verified information and human oversight.</p></div><div className="heading-actions"><button className="btn btn-secondary" disabled={health?.hosted} onClick={openReport}><FileText size={16}/> {health?.hosted ? 'Report intake disabled' : 'Report incident'}</button><button className="btn btn-primary" disabled={busy} onClick={runDemo}><RefreshCw size={15} className={busy ? 'spin' : ''}/> {busy ? 'Running workflow…' : 'Run demo flow'}</button></div></section>
      <div className="notice-bar"><div className="notice-icon"><Shield size={16}/></div><div><b>Safety controls active</b><span>Every official alert requires authorized human approval. Demo channels are simulated.</span></div><span className="notice-state">ENFORCED</span></div>
      {health?.hosted && <div className="demo-warning hosted-demo-notice"><AlertTriangle size={16}/><span><b>Hosted AI is synthetic-demo only.</b> The NVIDIA Free endpoint logs prompts and outputs and is not for sensitive or production use. Only the built-in sample may be sent; real report intake is disabled.</span></div>}
      {error && <div className="error-banner"><AlertTriangle size={17}/><span>{error}</span><button onClick={() => setError('')}><X size={16}/></button></div>}
      {!health && <div className="error-banner"><Activity size={17}/><span>Connecting to the RoadGuard API… Use “Run demo flow” once the backend is started.</span></div>}
      <div className="metric-grid">
        <Metric icon={<Siren size={18}/>} label="Active incidents" value={String(incidents.filter(i => i.status !== 'resolved').length).padStart(2, '0')} trend="Needs review" color="red"/>
        <Metric icon={<Clock3 size={18}/>} label="Avg. response time" value="—" trend="Not enough live data" color="blue"/>
        <Metric icon={<Route size={18}/>} label="Routes verified" value={selected?.routes?.length ? String(selected.routes.length).padStart(2, '0') : '—'} trend={health?.services?.maps ? 'Google Routes connected' : 'Maps not configured'} color="amber"/>
        <Metric icon={<Users size={18}/>} label="Responders online" value="03" trend="Synthetic workspace" color="green"/>
      </div>
      <div className="content-grid">
        <section className="panel incident-panel">
          <div className="panel-head"><div><div className="panel-title"><span className="red-pip"/> Priority incidents</div><p>Reports requiring coordinated response</p></div><button className="text-button" onClick={openReport}>{health?.hosted ? 'Report intake disabled' : 'View reports'} <ArrowRight size={14}/></button></div>
          {incidents.length ? <div className="incident-list">{incidents.slice(0, 4).map(item => <button key={item.id} className={`incident-row ${selected?.id === item.id ? 'selected' : ''}`} onClick={() => setSelectedId(item.id)}>
            <div className={`incident-type ${item.severity.toLowerCase()}`}><CarIcon/></div><div className="incident-copy"><div className="incident-name">{item.title}<span className={`priority ${item.severity.toLowerCase()}`}>{item.severity}</span></div><div className="incident-location"><MapPin size={12}/>{item.location}</div></div><div className="incident-time">{timeLabel(item.created_at)}<span className={`status-badge ${item.status}`}>{item.status.replaceAll('_', ' ')}</span></div><ArrowRight size={15} className="row-arrow"/>
          </button>)}</div> : <div className="empty-state"><div className="empty-icon"><Siren size={20}/></div><b>No incidents in queue</b><span>Run the synthetic demo flow or submit a public report.</span><button className="btn btn-secondary" onClick={runDemo}>Create demo incident</button></div>}
          <div className="map-card"><div className="map-heading"><div><div className="map-title"><Crosshair size={15}/> Incident location</div><span>{selected?.location || 'Waiting for incident report'}</span></div><div className="schematic-tag">SCHEMATIC • NOT LIVE MAP</div></div>
            <div className={`map-schematic ${health?.services?.maps && selected && !mapImageError ? 'live-map-mode' : ''}`}>{health?.services?.maps && selected && !mapImageError && <img className="live-map-image" alt="Google Maps road map centered on the reported incident" onError={() => setMapImageError(true)} src={`${API}/api/map/static?lat=${selected.lat}&lng=${selected.lng}${selected.routes?.[0]?.polyline ? `&route=${encodeURIComponent(selected.routes[0].polyline)}` : ''}`} />}<div className="map-gridline grid-a"/><div className="map-gridline grid-b"/><div className="map-road road-one"/><div className="map-road road-two"/><div className="map-road road-three"/><div className="map-road road-four"/><div className="map-block block-a"/><div className="map-block block-b"/><div className="map-block block-c"/><div className="map-block block-d"/><div className="map-label label-one">HUSSAIN SAGAR</div><div className="map-label label-two">SECUNDERABAD</div><div className="map-label label-three">TANK BUND RD</div>{selected && <div className="incident-marker"><span/><i><Siren size={13}/></i></div>}<div className="map-water"><span>HUSSAIN SAGAR</span></div><div className="map-unavailable"><MapPin size={14}/>{health?.services?.maps && !mapImageError ? 'Google Maps · server key' : mapImageError ? 'Live map request unavailable' : 'Google Maps key not configured'}</div></div>
          </div>
        </section>
        <section className="panel workflow-panel">
          <div className="panel-head"><div><div className="panel-title">Agent execution trace <span className="trace-count">{ordered.length || 0}</span></div><p>Plan · tool calls · handoffs · observations</p></div><button className="icon-btn" onClick={load} aria-label="Refresh trace"><RefreshCw size={15}/></button></div>
          {selected ? <><div className="workflow-summary"><div><span className="summary-label">CURRENT INCIDENT</span><b>{selected.title}</b></div><span className={`mode-pill ${selected.mode === 'live_ai' || selected.mode === 'live_ai_synthetic_demo' ? 'live' : ''}`}>{selected.mode === 'live_ai' ? 'LIVE AI · GEMINI' : selected.mode === 'live_ai_synthetic_demo' ? 'LIVE AI · NVIDIA FREE · SYNTHETIC' : selected.mode === 'live_services_unavailable' ? 'SERVICES UNAVAILABLE' : 'DEMO SIMULATION'}</span></div>
            <div className="timeline">{ordered.length ? ordered.map((step, index) => <div className="timeline-step" key={step.id || index}><div className={`step-icon ${step.state}`}><StepIcon agent={step.agent} kind={step.kind}/></div><div className="step-main"><div className="step-top"><b>{step.agent}</b><span>{timeLabel(step.at)}</span></div><div className="step-kind">{step.kind}</div><div className="step-detail"><span className="detail-label">PLAN</span>{step.input}</div><div className="step-detail"><span className="detail-label">OBSERVATION</span>{step.observation}</div><details><summary>Tool output <ChevronDown size={12}/></summary><div className="tool-output"><span className="detail-label">INPUT</span><p>{step.input}</p><span className="detail-label">OUTPUT</span><p>{step.output}</p></div></details></div></div>) : <div className="trace-empty">No execution trace yet. Start a synthetic demo to inspect each agent handoff.</div>}</div>
            <div className="workflow-footer"><div><span className="pulse-dot"/><span>{ordered.length ? 'Workflow reached review gate' : 'Awaiting report'}</span></div><span>BOUNDED • 6 SPECIALISTS</span>{selected.status !== 'resolved' && <button className="resolve-inline" onClick={resolve} disabled={busy}><CheckCheck size={12}/> Resolve</button>}</div><div className="authority-console"><div><Shield size={14}/><span><b>Traffic-police verification</b><small>{health?.services?.firebase ? 'Firebase Auth configured · bearer token sent only to backend' : 'Firebase Auth not configured · verification disabled'}</small></span></div><input type="password" aria-label="Firebase Auth ID token" placeholder={health?.services?.firebase ? "Paste authorized Firebase ID token" : "Configure Firebase to enable verification"} value={authToken} onChange={e => setAuthToken(e.target.value)} disabled={!health?.services?.firebase}/><label className="pin-confirm"><input type="checkbox" aria-label="Confirm reported map pin" checked={confirmReportedPin} onChange={e => setConfirmReportedPin(e.target.checked)} disabled={!health?.services?.firebase}/> Confirm reported pin</label><button className="btn btn-verify" onClick={verify} disabled={busy || !health?.services?.firebase || !authToken || !confirmReportedPin}>Verify incident</button></div>
          </> : <div className="empty-state compact"><b>Select an incident</b><span>Execution details will appear here.</span></div>}
        </section>
      </div>
      <div className="lower-grid">
        <section className="panel channels-panel"><div className="panel-head"><div><div className="panel-title">Alert channels <span className="simulation-chip">SIMULATED</span></div><p>Previews only · No external dispatch configured</p></div><button className="icon-btn" onClick={() => notify('All four channels are simulation previews.')}><MoreHorizontal size={17}/></button></div>
          <div className="channel-grid"><Channel icon={<TrafficCone size={17}/>} name="Roadside hoardings" text="Digital board preview"/><Channel icon={<Radio size={17}/>} name="Radio broadcast" text="Script preview"/><Channel icon={<MessageSquare size={17}/>} name="Mobile notifications" text="Push preview"/><Channel icon={<Volume2 size={17}/>} name="Roadside speakers" text="Audio cue preview"/></div>
          <div className="approval-row"><div className="approval-lock"><ShieldCheck size={15}/></div><div><b>{selected?.alert_state === 'approved_simulated' ? 'Human approval recorded' : 'Awaiting human approval'}</b><span>Approval does not publish external alerts.</span></div><button className="btn btn-approve" disabled={!selected || busy || selected.alert_state === 'approved_simulated'} onClick={approve}><Check size={15}/>{selected?.alert_state === 'approved_simulated' ? 'Approved' : 'Review & approve'}</button></div>
        </section>
        <section className="panel team-panel" id="agent-team"><div className="panel-head"><div><div className="panel-title">Specialist team <span className="agent-total">06</span></div><p>Goal-driven handoffs · bounded run</p></div><button className="text-button" onClick={() => notify('Six specialist roles are registered in the bounded orchestrator.')}>Architecture <ExternalLink size={13}/></button></div>
          <div className="agent-list">{agentMeta.map(([num, name, desc]) => {const agentSteps=ordered.filter(step => step.agent === name);const step=name === 'Alternative Route Planner' ? agentSteps.find(step => step.kind.includes('authorization gate') || step.kind.includes('google_routes')) || agentSteps.find(step => step.kind === 'specialist handoff') : agentSteps.find(step => step.kind === 'specialist handoff');const state=step?.state || '';const label=state === 'blocked' ? 'BLOCKED' : state === 'simulated' ? 'SIMULATED' : state ? 'DONE' : 'IDLE';return <div className="agent-row" key={num}><span className={`agent-number ${step ? 'done' : ''}`}>{step ? <Check size={13}/> : num}</span><span className="agent-name">{name}<small>{desc}</small></span><span className={`agent-state ${state}`}>{label}</span></div>})}</div>
        </section>
      </div>
      <footer className="footer"><span><Command size={13}/> ROADGUARD AI <i>·</i> CONTROL ROOM</span><span>BUILD 0.1.0 <i>·</i> LOCAL-FIRST PROTOTYPE</span></footer>
    </main>
    {showReport && <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) setShowReport(false) }}><form className="report-modal" onSubmit={submitReport}><div className="modal-head"><div><span className="eyebrow">PUBLIC REPORT INTAKE</span><h2>Report an incident</h2></div><button type="button" className="icon-btn" onClick={() => setShowReport(false)}><X size={18}/></button></div><div className="demo-warning"><AlertTriangle size={16}/><span>Local prototype only: use synthetic details. The hosted deployment disables this intake and sends only its built-in demo fixture to hosted AI.</span></div><label>Incident title<input required minLength={4} placeholder="e.g. Two-car collision" value={report.title} onChange={e => setReport({ ...report, title: e.target.value })}/></label><label>Location description<input required minLength={3} placeholder="Street, landmark or junction" value={report.location} onChange={e => setReport({ ...report, location: e.target.value })}/></label><label>What happened?<textarea required minLength={8} rows={4} placeholder="Describe what you observed. Avoid assumptions." value={report.description} onChange={e => setReport({ ...report, description: e.target.value })}/></label><div className="coordinate-row"><label>Incident latitude<input type="number" step="any" required value={report.lat} onChange={e => setReport({ ...report, lat: e.target.value })}/></label><label>Incident longitude<input type="number" step="any" required value={report.lng} onChange={e => setReport({ ...report, lng: e.target.value })}/></label></div><div className="coordinate-row"><label>Route destination latitude<input type="number" step="any" placeholder="Optional" value={report.destination_lat} onChange={e => setReport({ ...report, destination_lat: e.target.value })}/></label><label>Route destination longitude<input type="number" step="any" placeholder="Optional" value={report.destination_lng} onChange={e => setReport({ ...report, destination_lng: e.target.value })}/></label></div><div className="modal-actions"><button type="button" className="btn btn-secondary" onClick={() => setShowReport(false)}>Cancel</button><button type="submit" className="btn btn-primary" disabled={busy || health?.hosted}>{busy ? 'Submitting…' : 'Submit report'} <ArrowRight size={15}/></button></div></form></div>}
    {toast && <div className="toast"><Check size={15}/>{toast}</div>}
  </div>
}

function Metric({ icon, label, value, trend, color }: { icon: React.ReactNode; label: string; value: string; trend: string; color: string }) {
  return <div className="metric-card"><div className={`metric-icon ${color}`}>{icon}</div><span className="metric-label">{label}</span><div className="metric-value">{value}</div><div className="metric-trend"><span className={`trend-dot ${color}`}/>{trend}</div><ArrowDownRight className="metric-arrow" size={14}/></div>
}
function Channel({ icon, name, text }: { icon: React.ReactNode; name: string; text: string }) { return <div className="channel"><span className="channel-icon">{icon}</span><div><b>{name}</b><small>{text}</small></div><span className="channel-sim">SIM</span></div> }
function StepIcon({ agent, kind }: { agent: string; kind: string }) { if (kind.toLowerCase().includes('tool')) return <Command size={14}/>; if (agent.toLowerCase().includes('route')) return <Navigation size={14}/>; if (agent.toLowerCase().includes('alert')) return <Bell size={14}/>; if (agent.toLowerCase().includes('verification')) return <ShieldCheck size={14}/>; if (agent.toLowerCase().includes('traffic')) return <TrafficCone size={14}/>; return <Activity size={14}/> }
function CarIcon() { return <span className="car-symbol"><Flame size={16}/></span> }

export default App
