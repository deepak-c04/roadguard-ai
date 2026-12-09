import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity, AlertTriangle, ArrowDownRight, ArrowRight, Bell, Check,
  CheckCheck, ChevronDown, CircleHelp, Clock3, Command, Crosshair,
  ExternalLink, FileText, Flame, Headphones, MapPin, Menu, MessageSquare,
  MoreHorizontal, Navigation, Radio, RefreshCw, Route, Shield, ShieldCheck,
  Siren, TrafficCone, Users, Volume2, X,
} from 'lucide-react'

type Trace = { id: string; agent: string; kind: string; input: string; output: string; observation: string; state: string; at: string }
type RouteOption = { duration?: string; distance_meters?: number; description?: string; polyline?: string; source?: string }
type Incident = { id: string; title: string; location: string; description: string; severity: string; status: string; source?: string; created_at: string; lat?: number; lng?: number; trace: Trace[]; routes?: RouteOption[]; alert_state?: string; mode?: string; verification?: string }
type Health = { mode: string; hosted?: boolean; hosted_ai_policy?: string; services: Record<string, boolean>; status: Record<string, string> }
const API = import.meta.env.VITE_API_BASE ?? (import.meta.env.DEV ? 'http://localhost:8000' : '')
// Google Maps Demo Keys are browser-visible and strictly for no-billing prototypes.
const GOOGLE_MAPS_DEMO_KEY = import.meta.env.VITE_GOOGLE_MAPS_DEMO_KEY?.trim() ?? ''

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
function formatDuration(value?: string) {
  if (!value) return 'Duration unavailable'
  const seconds = Number.parseFloat(value)
  return Number.isFinite(seconds) ? `${Math.max(1, Math.round(seconds / 60))} min` : value
}
function formatDistance(value?: number) {
  return typeof value === 'number' && Number.isFinite(value) ? `${(value / 1000).toFixed(1)} km` : 'Distance unavailable'
}

function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const [showReport, setShowReport] = useState(false)
  const [report, setReport] = useState({ title: '', location: '', description: '', lat: '', lng: '', destination_lat: '', destination_lng: '' })
  const [toast, setToast] = useState('')
  const [authToken, setAuthToken] = useState('')
  const [operatorEmail, setOperatorEmail] = useState('')
  const [operatorPassword, setOperatorPassword] = useState('')
  const [authExpiresAt, setAuthExpiresAt] = useState(0)
  const [rejectionNote, setRejectionNote] = useState('')
  const [confirmReportedPin, setConfirmReportedPin] = useState(false)
  const [mapImageError, setMapImageError] = useState(false)
  const [mapImageLoaded, setMapImageLoaded] = useState(false)
  const menuButtonRef = useRef<HTMLButtonElement>(null)
  const mapCanvasRef = useRef<HTMLDivElement>(null)
  const googleMapRef = useRef<any>(null)
  const googleMarkerRef = useRef<any>(null)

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
  useEffect(() => () => { if ('speechSynthesis' in window) window.speechSynthesis.cancel() }, [])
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
  useEffect(() => { setMapImageError(false); setMapImageLoaded(false) }, [selectedId])
  useEffect(() => {
    if (!GOOGLE_MAPS_DEMO_KEY || !selected || typeof selected.lat !== 'number' || typeof selected.lng !== 'number') return
    let cancelled = false
    const initializeMap = async () => {
      let maps = (window as any).google?.maps
      if (!maps?.Map) {
        await new Promise<void>((resolve, reject) => {
          let script = document.getElementById('roadguard-google-maps-demo') as HTMLScriptElement | null
          const created = !script
          if (!script) {
            script = document.createElement('script')
            script.id = 'roadguard-google-maps-demo'
            script.async = true
            script.defer = true
            script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(GOOGLE_MAPS_DEMO_KEY)}&v=weekly&loading=async&callback=__roadguardGoogleMapsReady`
          }
          ;(window as any).__roadguardGoogleMapsReady = () => {
            delete (window as any).__roadguardGoogleMapsReady
            resolve()
          }
          script.addEventListener('error', () => {
            delete (window as any).__roadguardGoogleMapsReady
            script?.remove()
            reject(new Error('Google Maps JavaScript API failed to load'))
          }, { once: true })
          if (created) document.head.appendChild(script)
        })
        maps = (window as any).google?.maps
      }
      if (cancelled || !mapCanvasRef.current) return
      if (!maps?.Map || !maps?.Marker) throw new Error('Google Maps JavaScript API loaded without its map libraries')
      const center = { lat: selected.lat!, lng: selected.lng! }
      if (!googleMapRef.current) {
        googleMapRef.current = new maps.Map(mapCanvasRef.current, {
          center, zoom: 15, mapTypeControl: false, streetViewControl: false,
          fullscreenControl: false, clickableIcons: false,
        })
      } else {
        googleMapRef.current.setCenter(center)
      }
      googleMarkerRef.current?.setMap(null)
      googleMarkerRef.current = new maps.Marker({
        map: googleMapRef.current, position: center,
        title: `${selected.verification === 'verified' ? 'Verified incident' : 'Unverified report'}: ${selected.location}`,
      })
      setMapImageLoaded(true)
      setMapImageError(false)
    }
    void initializeMap().catch(() => { if (!cancelled) { setMapImageError(true); setMapImageLoaded(false) } })
    return () => { cancelled = true }
  }, [selectedId, selected?.lat, selected?.lng, selected?.location, selected?.verification])
  useEffect(() => { setConfirmReportedPin(false) }, [selectedId])
  useEffect(() => {
    if (!authExpiresAt) return
    const remaining = authExpiresAt - Date.now()
    if (remaining <= 0) { setAuthToken(''); setAuthExpiresAt(0); notify('Firebase session expired. Sign in again.'); return }
    const timer = window.setTimeout(() => { setAuthToken(''); setAuthExpiresAt(0); setConfirmReportedPin(false); notify('Firebase session expired. Sign in again.') }, remaining)
    return () => window.clearTimeout(timer)
  }, [authExpiresAt])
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
  const fillSyntheticSample = () => setReport({
    title: 'Synthetic sample incident', location: 'Synthetic Junction, Hyderabad',
    description: 'Synthetic sample only: two vehicles are stopped near the curb. No injury or lane closure has been verified.',
    lat: '17.4012', lng: '78.4012', destination_lat: '17.4250', destination_lng: '78.4730',
  })

  const post = async (path: string, body: unknown = {}, token = '') => {
    const response = await fetch(`${API}${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify(body) })
    const result = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(result.detail || `Request failed (${response.status})`)
    return result
  }
  const signIn = async (event: React.FormEvent) => {
    event.preventDefault(); setBusy(true); setError('')
    try {
      const response = await fetch(`${API}/api/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email: operatorEmail.trim(), password: operatorPassword }) })
      const result = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(result.detail || `Sign-in failed (${response.status})`)
      setAuthToken(result.id_token); setAuthExpiresAt(Date.now() + Math.max(60, Number(result.expires_in || 3600)) * 1000)
      setOperatorPassword(''); setConfirmReportedPin(false)
      notify('Signed in. The API checks your traffic_police role for each action.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Firebase sign-in unavailable') }
    finally { setOperatorPassword(''); setBusy(false) }
  }
  const signOut = () => { setAuthToken(''); setAuthExpiresAt(0); setConfirmReportedPin(false); notify('Operator session cleared from this page.') }
  const runDemo = async () => {
    setBusy(true); setError('')
    try {
      const hosted = Boolean(health?.hosted)
      const result = await post(hosted ? '/api/demo/simulate' : '/api/demo/run', {})
      await load(); setSelectedId(result.incident.id)
      if (hosted) notify('Scripted synthetic simulation completed. AI, Routes, and alert dispatch were not called.')
      else {
        const failure = result.incident.trace?.find((step: Trace) => step.kind === 'specialist handoff' && step.state === 'blocked' && /failed \(/i.test(step.observation))
        if (failure) setError(`Demo stopped safely: ${failure.observation}`)
        else notify('Synthetic incident workflow completed. No external alert was sent.')
      }
    }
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
    try { await post(`/api/incidents/${selected.id}/resolve`, { resolution_note: selected.source === 'synthetic_demo' ? 'Synthetic incident resolved for demo.' : 'Incident resolution confirmed by traffic-police operator.' }, authToken); await load(); notify('Resolution recorded in the incident log.') }
    catch (e) { setError(e instanceof Error ? e.message : 'Resolution unavailable') }
    finally { setBusy(false) }
  }
  const reject = async () => {
    if (!selected || rejectionNote.trim().length < 8) return
    setBusy(true); setError('')
    try {
      await post(`/api/incidents/${selected.id}/reject`, { rejection_note: rejectionNote.trim() }, authToken)
      setRejectionNote(''); await load(); notify('Traffic-police rejection recorded. Routes and prior approvals were cleared.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Rejection unavailable') }
    finally { setBusy(false) }
  }
  const speakAlert = () => {
    const text = selected ? `${selected.verification === 'verified' ? 'Verified traffic incident' : 'Unverified incident report'} near ${selected.location}. Follow official traffic-police directions.` : ''
    if (!text) return
    if (!('speechSynthesis' in window)) { notify('Speech preview is unavailable in this browser.'); return }
    window.speechSynthesis.cancel()
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(text))
    notify('Browser speech preview only. Nothing was broadcast.')
  }
  const scrollTo = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    if (menuOpen) closeMenu()
  }
  const alertPreview = selected?.status === 'rejected'
    ? 'This report was rejected by traffic police. No alert should be issued.'
    : selected?.status === 'resolved'
      ? 'This incident is resolved. No active warning should be issued.'
      : selected
        ? `${selected.verification === 'verified' ? 'Verified traffic incident' : 'Unverified incident report'} near ${selected.location}. Follow official traffic-police directions.`
        : 'No incident selected. Run the synthetic demo to generate a preview.'
  const selectedAgentFailure = ordered.find(step => step.kind === 'specialist handoff' && step.state === 'blocked' && /failed \(/i.test(step.observation))
  const selectedSafetyReviewFailure = ordered.some(step => step.agent === 'Human Safety Review Loop' && step.state === 'blocked')
  const selectedApprovalBlocked = Boolean(selected && selected.source !== 'synthetic_demo'
    && (selected.verification !== 'verified' || selectedAgentFailure || selectedSafetyReviewFailure
      || selected.mode === 'local_ollama_failed' || selected.mode === 'local_ollama_blocked'))
  const approvalRecorded = selected?.alert_state === 'approved_simulated'
  const approvalTerminal = selected?.status === 'rejected' || selected?.status === 'resolved'
  const latestDemo = incidents.find(item => item.source === 'synthetic_demo')
  const latestScriptedSimulation = latestDemo?.mode === 'synthetic_simulation'
  const latestDemoFailure = latestDemo?.trace?.find(step => step.kind === 'specialist handoff' && step.state === 'blocked' && /failed \(/i.test(step.observation))
  const latestOllamaSuccess = latestDemo?.mode === 'local_ai_synthetic_demo'
  const latestOllamaFailure = latestDemo?.mode === 'local_ollama_failed' || latestDemo?.mode === 'local_ollama_blocked'
  const hasConfiguredService = ['gemini', 'vercel_ai_gateway', 'local_ollama', 'maps', 'routes', 'firebase', 'firebase_auth_login']
    .some(name => health?.services?.[name] === true)
  const overviewServiceLabel = health?.hosted
    ? hasConfiguredService ? 'HOSTED DEMO · PARTIAL SERVICES CONFIGURED · CALLS UNVERIFIED' : 'HOSTED DEMO · SERVICES NOT CONFIGURED'
    : health?.mode === 'live_credentials_configured'
      ? 'CREDENTIALS CONFIGURED · CALLS UNVERIFIED'
      : hasConfiguredService ? 'DEMO MODE · PARTIAL SERVICES CONFIGURED' : 'DEMO MODE · SERVICES NOT CONFIGURED'
  const gatewayStatus = latestOllamaSuccess
    ? '1 local inference · 5 rule-based follow-ups'
    : latestOllamaFailure
      ? 'Local Ollama stopped · no fallback'
      : latestScriptedSimulation
        ? 'Scripted simulation · no AI request'
      : latestDemoFailure
    ? 'Hosted AI request failed'
    : health?.services?.vercel_ai_gateway
      ? 'Configured · call unverified'
      : health?.services?.local_ollama
        ? 'Enabled · call unverified'
      : health?.services?.gemini
        ? 'Gemini configured · call unverified'
        : health?.hosted ? 'Unavailable' : 'Demo simulation'
  const routeStatus = selected?.routes?.length
    ? 'Live route response'
    : !health?.services?.routes
      ? 'Unavailable · Routes key missing'
      : selected?.verification !== 'verified'
        ? 'Blocked · police verification required'
        : 'Waiting for confirmed pin and destination'
  const featureCards = [
    { title: 'Accident report intake', status: health?.hosted ? 'Disabled · synthetic only' : 'Available locally', kind: health?.hosted ? 'blocked' : 'available', detail: health?.hosted ? 'Hosted demo accepts only its built-in synthetic sample; public report intake is disabled.' : 'Open the local report form and use synthetic details.', action: health?.hosted ? 'Why disabled' : 'Open report form', onOpen: openReport },
    { title: 'Six-agent analysis', status: gatewayStatus, kind: latestOllamaFailure || latestDemoFailure && !latestScriptedSimulation ? 'blocked' : latestOllamaSuccess ? 'available' : latestScriptedSimulation ? 'simulated' : health?.services?.vercel_ai_gateway || health?.services?.local_ollama || health?.services?.gemini ? 'unverified' : 'simulated', detail: latestOllamaSuccess ? 'One real local qwen3.5:9b call analyzed the built-in sample; five rule-based follow-ups remained simulated. No Routes or alert dispatch ran.' : latestOllamaFailure ? 'Local inference failed or the fixture gate blocked it. No retry or remote fallback was used; see the trace.' : latestScriptedSimulation ? 'The hosted button runs six scripted synthetic steps. It makes no AI request; the previous hosted AI attempt failed.' : latestDemoFailure ? 'The first specialist failed; downstream agents stopped. See the trace for the recorded reason.' : health?.hosted && !health?.services?.vercel_ai_gateway ? 'Hosted AI route is unavailable or unconfirmed; no live inference is assumed. Use the scripted synthetic walkthrough.' : health?.hosted ? 'Hosted AI is not confirmed. The hosted button runs a scripted simulation without making a model request.' : health?.services?.local_ollama ? 'Ollama is enabled on loopback only; one call will be attempted only for the built-in synthetic fixture. No remote fallback is used.' : health?.services?.gemini ? 'Gemini is configured but no successful response is confirmed yet.' : 'Without Gemini or local Ollama, the local demo uses labeled simulation output.', action: 'Open execution trace', onOpen: () => scrollTo('police-dashboard') },
    { title: 'Police verify / reject', status: health?.services?.firebase_auth_login ? 'Sign-in configured · unverified' : 'Unavailable · Firebase missing', kind: health?.services?.firebase_auth_login ? 'unverified' : 'blocked', detail: 'Protected actions require an authorized traffic-police Firebase account and a selected incident.', action: selected ? 'Open police controls' : 'Select an incident', onOpen: () => scrollTo('police-dashboard') },
    { title: 'Traffic map', status: mapImageLoaded ? 'Google Maps loaded · traffic not live' : mapImageError ? 'Schematic fallback active' : (GOOGLE_MAPS_DEMO_KEY || health?.services?.maps) ? 'Configured · loading' : 'Schematic · not live', kind: mapImageLoaded ? 'available' : 'simulated', detail: mapImageLoaded ? 'Google map imagery loaded. This prototype has no live traffic feed.' : 'The drawn map is a schematic; it is not Google imagery or live traffic.', action: 'Open map view', onOpen: () => scrollTo('incident-map') },
    { title: 'Alternative routes', status: routeStatus, kind: selected?.routes?.length ? 'available' : 'blocked', detail: 'Routes appear only after police verification, pin confirmation, a destination, and a successful Google Routes response.', action: 'Open route status', onOpen: () => scrollTo('incident-map') },
    { title: 'Alert channels', status: '4 previews · no dispatch', kind: 'simulated', detail: 'Hoardings, radio, mobile, and speakers are previews. Speaker playback is local browser speech only.', action: 'Open alert previews', onOpen: () => scrollTo('alert-approvals') },
    { title: 'Incident resolution', status: selected?.status === 'resolved' ? 'Selected incident resolved' : selected?.source === 'synthetic_demo' ? 'Available for demo incidents' : authToken ? 'Officer session active' : 'Requires police sign-in', kind: selected?.status === 'resolved' || selected?.source === 'synthetic_demo' || authToken ? 'available' : 'blocked', detail: 'Demo resolution updates the synthetic incident. Public incidents require an authorized traffic-police account.', action: 'Open selected incident', onOpen: () => scrollTo('police-dashboard') },
    { title: 'Duplicate assistance', status: health?.hosted ? 'Local intake only' : 'Available on reports', kind: health?.hosted ? 'unavailable' : 'available', detail: 'Exact duplicate reports reuse an incident and do not count as independent evidence.', action: health?.hosted ? 'Why unavailable' : 'Open report form', onOpen: openReport },
    { title: 'Incident records / API', status: health ? `${incidents.length} record${incidents.length === 1 ? '' : 's'} loaded` : 'Connecting', kind: health ? 'available' : 'unverified', detail: 'Refresh reads the current incident list from the backend.', action: 'Refresh records', onOpen: () => { void load() } },
  ]

  return <div className="app-shell">
    <aside id="operator-navigation" className={`sidebar ${menuOpen ? 'sidebar-open' : ''}`}>
      <div className="brand"><div className="brand-icon"><ShieldCheck size={19}/></div><div><b>ROADGUARD</b><span>AI INCIDENT COMMAND</span></div><button className="icon-btn mobile-close" aria-label="Close navigation menu" onClick={closeMenu}><X size={18}/></button></div>
      <div className="workspace"><div className="workspace-avatar">HY</div><div><b>Demo Control</b><span>Synthetic workspace</span></div><ChevronDown size={15}/></div>
      <div className="nav-label">COMMAND</div>
      <nav className="nav-list">
        <button className="nav-item active" onClick={() => scrollTo('overview')}><Activity size={17}/>Live overview<span className="nav-count">01</span></button>
        <button className="nav-item" onClick={openReport}><FileText size={17}/>Report Accident</button>
        <button className="nav-item" onClick={() => scrollTo('police-dashboard')}><ShieldCheck size={17}/>Traffic police dashboard</button>
        <button className="nav-item" onClick={() => scrollTo('incident-map')}><MapPin size={17}/>Traffic map · status only</button>
        <button className="nav-item" onClick={() => scrollTo('alert-approvals')}><Bell size={17}/>Alert approvals{selected?.alert_state === 'pending' && <i/>}</button>
        <button className="nav-item" onClick={() => document.getElementById('agent-team')?.scrollIntoView({ behavior: 'smooth' })}><Users size={17}/>Agent team</button>
      </nav>
      <div className="sidebar-bottom">
        <div className="on-call"><div className="on-call-title"><span className="pulse-dot"/> SYNTHETIC RESPONSE TEAM <span>3 DEMO</span></div><div className="avatars"><span>AS</span><span>RK</span><span>+1</span><small>Sample responders · not live</small></div></div>
        <button type="button" className="nav-item" onClick={() => scrollTo('help-guidance')}><CircleHelp size={17}/>Help & guidance</button>
        <div className="user-card"><div className="user-avatar">OP</div><div><b>Operations Desk</b><span>Demo session · not signed in</span></div><MoreHorizontal size={18}/></div>
      </div>
    </aside>
    {menuOpen && <button className="mobile-scrim" aria-label="Close menu" tabIndex={-1} onClick={closeMenu} />}
    <main className="main-content">
      <header className="topbar"><div className="crumb"><button ref={menuButtonRef} className="icon-btn menu-toggle" aria-label="Open navigation menu" aria-expanded={menuOpen} aria-controls="operator-navigation" onClick={openMenu}><Menu size={19}/></button><span>Operations</span><span className="slash">/</span><b>{health?.hosted ? 'Synthetic demo' : 'Local overview'}</b></div><div className="top-actions"><div className="system-status"><span className="pulse-dot"/> {health?.hosted ? 'HOSTED DEMO · STATUS ONLY' : health?.mode === 'live_credentials_configured' ? 'SERVICES CONFIGURED' : 'DEMO MODE · API ONLINE'}</div><button className="icon-btn notifications" onClick={() => notify('No new notifications')} aria-label="Notifications"><Bell size={18}/><i/></button><div className="top-avatar">OP</div></div></header>
      <section className="page-heading" id="overview"><div><div className="eyebrow"><span className="live-indicator"/> {overviewServiceLabel} <span className="sep">·</span> SYNTHETIC DATA</div><h1>Incident command</h1><p>Coordinate response with verified information and human oversight.</p></div><div className="heading-actions"><button className="btn btn-secondary" disabled={health?.hosted} onClick={openReport}><FileText size={16}/> {health?.hosted ? 'Report intake disabled' : 'Report Accident'}</button><button className="btn btn-primary" disabled={busy} onClick={runDemo}><RefreshCw size={15} className={busy ? 'spin' : ''}/> {busy ? 'Running workflow…' : health?.hosted ? 'Run scripted simulation' : 'Run demo flow'}</button></div></section>
      <div className="notice-bar"><div className="notice-icon"><Shield size={16}/></div><div><b>Safety controls active</b><span>Every official alert requires authorized human approval. Demo channels are simulated.</span></div><span className="notice-state">ENFORCED</span></div>
      {health?.hosted && <div className="demo-warning hosted-demo-notice"><AlertTriangle size={16}/><span><b>Hosted walkthrough is a scripted simulation.</b> It makes no AI, Routes, or alert-dispatch call. A prior hosted AI request failed; the NVIDIA Free route logs prompts and outputs and is not for sensitive or production use. Real report intake remains disabled.</span></div>}
      {error && <div className="error-banner"><AlertTriangle size={17}/><span>{error}</span><button onClick={() => setError('')}><X size={16}/></button></div>}
      {!health && <div className="error-banner"><Activity size={17}/><span>Connecting to the RoadGuard API… Use “Run demo flow” once the backend is started.</span></div>}
      <section className="panel feature-panel" id="feature-availability" aria-labelledby="feature-availability-title">
        <div className="panel-head"><div><div className="panel-title" id="feature-availability-title">Feature availability <span className="trace-count">{featureCards.length}</span></div><p>Current environment status · unavailable features show why</p></div><button className="text-button" onClick={() => void load()}>Refresh status <RefreshCw size={13}/></button></div>
        <div className="feature-grid">{featureCards.map(feature => <article className="feature-card" key={feature.title}>
          <div className="feature-card-top"><b>{feature.title}</b><span className={`feature-state ${feature.kind}`}>{feature.status}</span></div>
          <p>{feature.detail}</p>
          <button className="feature-link" type="button" aria-label={feature.action} onClick={feature.onOpen}>{feature.action} <ArrowRight size={13}/></button>
        </article>)}</div>
      </section>
      <div className="metric-grid">
        <Metric icon={<Siren size={18}/>} label="Active incidents" value={String(incidents.filter(i => !['resolved', 'rejected'].includes(i.status)).length).padStart(2, '0')} trend="Needs review" color="red"/>
        <Metric icon={<Clock3 size={18}/>} label="Avg. response time" value="—" trend="Not enough live data" color="blue"/>
        <Metric icon={<Route size={18}/>} label="Routes verified" value={selected?.routes?.length ? String(selected.routes.length).padStart(2, '0') : '—'} trend={selected?.routes?.length ? 'Live route response' : health?.services?.routes ? 'No accepted route data' : 'Routes not configured'} color="amber"/>
        <Metric icon={<Users size={18}/>} label="Demo responders" value="03" trend="Sample roster · not live" color="green"/>
      </div>
      <div className="content-grid">
        <section className="panel incident-panel">
          <div className="panel-head"><div><div className="panel-title"><span className="red-pip"/> Priority incidents</div><p>Reports requiring coordinated response</p></div><button className="text-button" onClick={openReport}>{health?.hosted ? 'Report intake disabled' : 'View reports'} <ArrowRight size={14}/></button></div>
          {incidents.length ? <div className="incident-list">{incidents.slice(0, 4).map(item => <button key={item.id} className={`incident-row ${selected?.id === item.id ? 'selected' : ''}`} onClick={() => setSelectedId(item.id)}>
            <div className={`incident-type ${item.severity.toLowerCase()}`}><CarIcon/></div><div className="incident-copy"><div className="incident-name">{item.title}<span className={`priority ${item.severity.toLowerCase()}`}>{item.severity}</span></div><div className="incident-location"><MapPin size={12}/>{item.location}</div></div><div className="incident-time">{timeLabel(item.created_at)}<span className={`status-badge ${item.status}`}>{item.status.replaceAll('_', ' ')}</span></div><ArrowRight size={15} className="row-arrow"/>
          </button>)}</div> : <div className="empty-state"><div className="empty-icon"><Siren size={20}/></div><b>No incidents in queue</b><span>Run the synthetic demo flow or submit a public report.</span><button className="btn btn-secondary" onClick={runDemo}>Create demo incident</button></div>}
          <div className="map-card" id="incident-map"><div className="map-heading"><div><div className="map-title"><Crosshair size={15}/> Incident location</div><span>{selected?.location || 'Waiting for incident report'}</span></div><div className="schematic-tag">{mapImageLoaded ? 'GOOGLE MAPS · TRAFFIC NOT LIVE' : 'SCHEMATIC · NOT LIVE MAP'}</div></div>
            <div className={`map-schematic ${mapImageLoaded ? 'live-map-mode' : ''}`}>{GOOGLE_MAPS_DEMO_KEY && selected && <div ref={mapCanvasRef} className="google-map-canvas" aria-label="Google Maps base map with reported incident marker"/>}{!mapImageLoaded && health?.services?.maps && selected && !GOOGLE_MAPS_DEMO_KEY && !mapImageError && <img className="live-map-image" alt="Google Maps road map centered on the reported incident" onLoad={() => setMapImageLoaded(true)} onError={() => { setMapImageError(true); setMapImageLoaded(false) }} src={`${API}/api/map/static?lat=${selected.lat}&lng=${selected.lng}${selected.routes?.[0]?.polyline ? `&route=${encodeURIComponent(selected.routes[0].polyline)}` : ''}`} />}{!mapImageLoaded && <><div className="map-gridline grid-a"/><div className="map-gridline grid-b"/><div className="map-road road-one"/><div className="map-road road-two"/><div className="map-road road-three"/><div className="map-road road-four"/><div className="map-block block-a"/><div className="map-block block-b"/><div className="map-block block-c"/><div className="map-block block-d"/><div className="map-label label-one">HUSSAIN SAGAR</div><div className="map-label label-two">SECUNDERABAD</div><div className="map-label label-three">TANK BUND RD</div>{selected && <div className="incident-marker"><span/><i><Siren size={13}/></i></div>}<div className="map-water"><span>HUSSAIN SAGAR</span></div></>}<div className="map-unavailable"><MapPin size={14}/>{mapImageLoaded ? GOOGLE_MAPS_DEMO_KEY ? 'Google Maps base map loaded · no live traffic data' : 'Google Maps image loaded · no live traffic data' : mapImageError ? 'Live map request unavailable · schematic shown' : GOOGLE_MAPS_DEMO_KEY || health?.services?.maps ? 'Google Maps request pending' : 'Google Maps Demo key not configured · schematic shown'}</div></div>
            {selected?.routes?.length ? <div className="route-options" aria-label="Google Routes results"><div className="route-options-heading"><Route size={14}/> Google Routes results <span>LIVE RESPONSE</span></div>{selected.routes.map((route, index) => <div className="route-option" key={`${selected.id}-route-${index}`}><b>{index === 0 ? 'Recommended option' : `Alternative ${index}`}</b><span>{route.description || 'Google Routes option'}</span><small>{formatDistance(route.distance_meters)} · {formatDuration(route.duration)} · {route.source || 'Source unavailable'}</small></div>)}</div> : null}
          </div>
        </section>
        <section className="panel workflow-panel" id="police-dashboard">
          <div className="panel-head"><div><div className="panel-title">Agent execution trace <span className="trace-count">{ordered.length || 0}</span></div><p>Plan · tool calls · handoffs · observations</p></div><button className="icon-btn" onClick={load} aria-label="Refresh trace"><RefreshCw size={15}/></button></div>
          {selected ? <><div className="workflow-summary"><div><span className="summary-label">CURRENT INCIDENT</span><b>{selected.title}</b></div><span className={`mode-pill ${selectedAgentFailure || selected.mode === 'local_ollama_failed' || selected.mode === 'local_ollama_blocked' ? 'failed' : selected.mode === 'live_ai' || selected.mode === 'live_ai_synthetic_demo' || selected.mode === 'local_ai_synthetic_demo' ? 'live' : ''}`}>{selectedAgentFailure ? 'AI REQUEST FAILED · DOWNSTREAM STOPPED' : selected.mode === 'local_ai_synthetic_demo' ? 'LOCAL AI · QWEN3.5:9B · SYNTHETIC' : selected.mode === 'local_ollama_failed' ? 'LOCAL OLLAMA FAILED · STOPPED' : selected.mode === 'local_ollama_blocked' ? 'LOCAL OLLAMA FIXTURE BLOCKED' : selected.mode === 'live_ai' ? 'LIVE AI · GEMINI' : selected.mode === 'live_ai_synthetic_demo' ? 'LIVE AI · NVIDIA FREE · SYNTHETIC' : selected.mode === 'live_services_unavailable' ? 'SERVICES UNAVAILABLE' : 'DEMO SIMULATION'}</span></div>
            <div className="timeline">{ordered.length ? ordered.map((step, index) => <div className="timeline-step" key={step.id || index}><div className={`step-icon ${step.state}`}><StepIcon agent={step.agent} kind={step.kind}/></div><div className="step-main"><div className="step-top"><b>{step.agent}</b><span>{timeLabel(step.at)}</span></div><div className="step-kind">{step.kind}</div><div className="step-detail"><span className="detail-label">PLAN</span>{step.input}</div><div className="step-detail"><span className="detail-label">OBSERVATION</span>{step.observation}</div><details><summary>Tool output <ChevronDown size={12}/></summary><div className="tool-output"><span className="detail-label">INPUT</span><p>{step.input}</p><span className="detail-label">OUTPUT</span><p>{step.output}</p></div></details></div></div>) : <div className="trace-empty">No execution trace yet. Start a synthetic demo to inspect each agent handoff.</div>}</div>
            <div className="workflow-footer"><div><span className="pulse-dot"/><span>{ordered.length ? 'Workflow reached review gate' : 'Awaiting report'}</span></div><span>BOUNDED • 6 SPECIALISTS</span>{selected.status !== 'resolved' && selected.status !== 'rejected' && (selected.source === 'synthetic_demo' || selected.verification === 'verified') && <button className="resolve-inline" onClick={resolve} disabled={busy || (selected.source !== 'synthetic_demo' && !authToken)}><CheckCheck size={12}/> Resolve</button>}</div><div className="authority-console" id="police-review"><div className="authority-heading"><Shield size={14}/><span><b>Traffic-police review</b><small>{health?.services?.firebase ? 'Server checks Firebase tokens and the traffic_police role' : 'Firebase Admin is not configured · protected actions disabled'}</small></span></div>{authToken ? <div className="operator-session"><span>Signed in for this page only. The server checks your role on each action.</span><button type="button" className="signout-button" onClick={signOut}>Sign out</button></div> : <form className="operator-login" onSubmit={signIn}><input type="email" aria-label="Operator email" autoComplete="username" placeholder="Operator email" value={operatorEmail} onChange={e => setOperatorEmail(e.target.value)} disabled={!health?.services?.firebase_auth_login} required/><input type="password" aria-label="Operator password" autoComplete="current-password" placeholder={health?.services?.firebase_auth_login ? 'Firebase password' : 'Configure Firebase sign-in'} value={operatorPassword} onChange={e => setOperatorPassword(e.target.value)} disabled={!health?.services?.firebase_auth_login} required/><button type="submit" className="sign-in-button" disabled={busy || !health?.services?.firebase_auth_login}>Sign in</button></form>}<div className="police-actions"><label className="pin-confirm"><input type="checkbox" aria-label="Confirm reported map pin" checked={confirmReportedPin} onChange={e => setConfirmReportedPin(e.target.checked)} disabled={!authToken}/> Confirm reported pin</label><button className="btn btn-verify" onClick={verify} disabled={busy || !authToken || !confirmReportedPin || selected.status === 'rejected' || selected.status === 'resolved'}>Verify incident</button><input className="rejection-input" aria-label="Rejection reason" minLength={8} maxLength={500} placeholder="Reason to reject (8+ chars)" value={rejectionNote} onChange={e => setRejectionNote(e.target.value)} disabled={!authToken}/><button className="btn btn-reject" onClick={reject} disabled={busy || !authToken || rejectionNote.trim().length < 8 || selected.status === 'rejected' || selected.status === 'resolved'}>Reject report</button></div></div>
          </> : <div className="empty-state compact"><b>Select an incident</b><span>Execution details will appear here.</span></div>}
        </section>
      </div>
      <div className="lower-grid">
        <section className="panel channels-panel" id="alert-approvals"><div className="panel-head"><div><div className="panel-title">Alert channels <span className="simulation-chip">SIMULATED</span></div><p>Previews only · No external dispatch configured</p></div><button className="icon-btn" onClick={() => notify('All four channels are simulation previews.')}><MoreHorizontal size={17}/></button></div>
          <div className="channel-grid"><Channel icon={<TrafficCone size={17}/>} name="Roadside hoardings" text={alertPreview}/><Channel icon={<Radio size={17}/>} name="Radio broadcast" text={alertPreview}/><Channel icon={<MessageSquare size={17}/>} name="Mobile notifications" text={alertPreview}/><Channel icon={<Volume2 size={17}/>} name="Roadside speakers" text={alertPreview} action={speakAlert}/></div>
          <div className="approval-row"><div className="approval-lock"><ShieldCheck size={15}/></div><div><b>{approvalRecorded ? 'Human approval recorded' : selectedApprovalBlocked ? 'Review blocked · alerts blocked' : selected?.status === 'rejected' ? 'Report rejected · alerts blocked' : selected?.status === 'resolved' ? 'Incident resolved · alerts blocked' : 'Awaiting human approval'}</b><span>{selectedApprovalBlocked ? 'Public incidents need traffic-police verification and a passing specialist/safety review before approval.' : 'Approval does not publish external alerts.'}</span></div><button className="btn btn-approve" disabled={!selected || busy || approvalRecorded || approvalTerminal || selectedApprovalBlocked} onClick={approve}><Check size={15}/>{approvalRecorded ? 'Approved' : selectedApprovalBlocked ? 'Review blocked' : 'Review & approve'}</button></div>
        </section>
        <section className="panel team-panel" id="agent-team"><div className="panel-head"><div><div className="panel-title">Specialist team <span className="agent-total">06</span></div><p>Goal-driven handoffs · bounded run</p></div><button className="text-button" onClick={() => notify('Six specialist roles are registered in the bounded orchestrator.')}>Architecture <ExternalLink size={13}/></button></div>
          <div className="agent-list">{agentMeta.map(([num, name, desc]) => {const agentSteps=ordered.filter(step => step.agent === name);const step=name === 'Alternative Route Planner' ? agentSteps.find(step => step.kind.includes('authorization gate') || step.kind.includes('google_routes')) || agentSteps.find(step => step.kind === 'specialist handoff') : agentSteps.find(step => step.kind === 'specialist handoff');const state=step?.state || '';const label=state === 'blocked' ? 'BLOCKED' : state === 'simulated' ? 'SIMULATED' : state ? 'DONE' : 'IDLE';return <div className="agent-row" key={num}><span className={`agent-number ${step ? 'done' : ''}`}>{step ? <Check size={13}/> : num}</span><span className="agent-name">{name}<small>{desc}</small></span><span className={`agent-state ${state}`}>{label}</span></div>})}</div>
        </section>
      </div>
      <section className="panel feature-panel" id="help-guidance" aria-labelledby="help-guidance-title">
        <div className="panel-head"><div><div className="panel-title" id="help-guidance-title"><CircleHelp size={15}/> Help & guidance</div><p>How to use this synthetic control room safely</p></div><button type="button" className="text-button" onClick={() => scrollTo('overview')}>Back to overview <ArrowRight size={13}/></button></div>
        <div className="feature-grid">
          <article className="feature-card"><div className="feature-card-top"><b>Start with the built-in demo</b><span className="feature-state simulated">SYNTHETIC</span></div><p>Run demo flow uses a fictional incident. Read each specialist handoff in the execution trace. It does not report a real emergency.</p></article>
          <article className="feature-card"><div className="feature-card-top"><b>If an agent or review fails</b><span className="feature-state blocked">STOP</span></div><p>Review the trace and treat its output as unverified. Public incidents need traffic-police verification and passing specialist/safety review before approval.</p></article>
          <article className="feature-card"><div className="feature-card-top"><b>Routes require verified inputs</b><span className="feature-state blocked">GATED</span></div><p>Police authorization, confirmed incident location, destination, and a configured Google Routes service are required. The drawn map is only a schematic.</p></article>
          <article className="feature-card"><div className="feature-card-top"><b>Alerts are previews</b><span className="feature-state simulated">NO DISPATCH</span></div><p>No alert channel is connected. Speaker playback is local browser speech only; it is not broadcast to the public.</p></article>
          <article className="feature-card"><div className="feature-card-top"><b>Hosted demo privacy</b><span className="feature-state unavailable">SAMPLE ONLY</span></div><p>Hosted AI accepts only the bundled synthetic sample. The NVIDIA Free endpoint logs prompts and outputs; never enter real incident or personal data.</p></article>
          <article className="feature-card"><div className="feature-card-top"><b>Why controls are disabled</b><span className="feature-state blocked">CONFIGURATION</span></div><p>Police verification needs Firebase authorization; route planning needs Google Maps credentials. Hosted report intake is disabled by design.</p></article>
        </div>
      </section>
      <footer className="footer"><span><Command size={13}/> ROADGUARD AI <i>·</i> CONTROL ROOM</span><span>BUILD 0.1.0 <i>·</i> LOCAL-FIRST PROTOTYPE</span></footer>
    </main>
    {showReport && <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) setShowReport(false) }}><form className="report-modal" onSubmit={submitReport}><div className="modal-head"><div><span className="eyebrow">PUBLIC REPORT INTAKE</span><h2>Report an incident</h2></div><button type="button" className="icon-btn" onClick={() => setShowReport(false)}><X size={18}/></button></div><div className="demo-warning"><AlertTriangle size={16}/><span>Local prototype only: use synthetic details. The hosted deployment disables this intake and sends only its built-in demo fixture to hosted AI.</span></div><button type="button" className="sample-report-button" onClick={fillSyntheticSample}>Fill built-in synthetic sample</button><label>Incident title<input required minLength={4} placeholder="e.g. Two-car collision" value={report.title} onChange={e => setReport({ ...report, title: e.target.value })}/></label><label>Location description<input required minLength={3} placeholder="Street, landmark or junction" value={report.location} onChange={e => setReport({ ...report, location: e.target.value })}/></label><label>What happened?<textarea required minLength={8} rows={4} placeholder="Describe what you observed. Avoid assumptions." value={report.description} onChange={e => setReport({ ...report, description: e.target.value })}/></label><p className="location-entry-note">No location lookup is configured. Enter coordinates you can verify; the system will not guess a map pin.</p><div className="coordinate-row"><label>Incident latitude<input type="number" min="-90" max="90" step="any" required placeholder="Required" value={report.lat} onChange={e => setReport({ ...report, lat: e.target.value })}/></label><label>Incident longitude<input type="number" min="-180" max="180" step="any" required placeholder="Required" value={report.lng} onChange={e => setReport({ ...report, lng: e.target.value })}/></label></div><div className="coordinate-row"><label>Route destination latitude<input type="number" min="-90" max="90" step="any" required={Boolean(report.destination_lng)} placeholder="Optional; routes need both" value={report.destination_lat} onChange={e => setReport({ ...report, destination_lat: e.target.value })}/></label><label>Route destination longitude<input type="number" min="-180" max="180" step="any" required={Boolean(report.destination_lat)} placeholder="Optional; routes need both" value={report.destination_lng} onChange={e => setReport({ ...report, destination_lng: e.target.value })}/></label></div><div className="modal-actions"><button type="button" className="btn btn-secondary" onClick={() => setShowReport(false)}>Cancel</button><button type="submit" className="btn btn-primary" disabled={busy || health?.hosted}>{busy ? 'Submitting…' : 'Submit report'} <ArrowRight size={15}/></button></div></form></div>}
    {toast && <div className="toast"><Check size={15}/>{toast}</div>}
  </div>
}

function Metric({ icon, label, value, trend, color }: { icon: React.ReactNode; label: string; value: string; trend: string; color: string }) {
  return <div className="metric-card"><div className={`metric-icon ${color}`}>{icon}</div><span className="metric-label">{label}</span><div className="metric-value">{value}</div><div className="metric-trend"><span className={`trend-dot ${color}`}/>{trend}</div><ArrowDownRight className="metric-arrow" size={14}/></div>
}
function Channel({ icon, name, text, action }: { icon: React.ReactNode; name: string; text: string; action?: () => void }) { return <div className="channel"><span className="channel-icon">{icon}</span><div><b>{name}</b><small>{text}</small></div>{action ? <button className="channel-sim channel-action" onClick={action} aria-label="Play local speaker preview">PLAY</button> : <span className="channel-sim">SIM</span>}</div> }
function StepIcon({ agent, kind }: { agent: string; kind: string }) { if (kind.toLowerCase().includes('tool')) return <Command size={14}/>; if (agent.toLowerCase().includes('route')) return <Navigation size={14}/>; if (agent.toLowerCase().includes('alert')) return <Bell size={14}/>; if (agent.toLowerCase().includes('verification')) return <ShieldCheck size={14}/>; if (agent.toLowerCase().includes('traffic')) return <TrafficCone size={14}/>; return <Activity size={14}/> }
function CarIcon() { return <span className="car-symbol"><Flame size={16}/></span> }

export default App
