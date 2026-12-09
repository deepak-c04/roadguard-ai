import { chromium } from 'playwright'

const ui = process.env.ROADGUARD_UI ?? 'http://127.0.0.1:15174'
const api = process.env.ROADGUARD_API ?? 'http://127.0.0.1:18741'
const isolatedSQLite = process.env.ROADGUARD_DB_PATH ?? 'set by the API server'
const browser = await chromium.launch({ headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' })
const page = await browser.newPage({ viewport: { width: 1440, height: 960 } })
page.setDefaultTimeout(9000)
const pageErrors = []
const consoleErrors = []
const externalRequests = []
const reportRequests = []
page.on('pageerror', error => pageErrors.push(error.message))
page.on('console', message => { if (message.type() === 'error') consoleErrors.push(message.text()) })
page.on('request', request => {
  const origin = new URL(request.url()).origin
  if (![ui, api].includes(origin)) externalRequests.push(request.url())
  if (request.url() === `${api}/api/reports`) reportRequests.push(request)
})
await page.addInitScript(() => {
  window.__roadguardSpeechTexts = []
  Object.defineProperty(window, 'speechSynthesis', { configurable: true, value: {
    cancel() {}, speak(utterance) { window.__roadguardSpeechTexts.push(utterance.text) },
  } })
  Object.defineProperty(window, 'SpeechSynthesisUtterance', { configurable: true, value: function (text) { this.text = text } })
})
await page.route('**/*', route => {
  const origin = new URL(route.request().url()).origin
  if (![ui, api].includes(origin)) return route.abort('blockedbyclient')
  return route.continue()
})

const checks = []
const add = (name, passed, evidence) => {
  checks.push({ name, result: passed ? 'PASS' : 'FAIL', evidence })
  if (!passed) throw new Error(`${name}: ${JSON.stringify(evidence)}`)
  console.log(`PASS ${name}`)
}

try {
  const healthResponse = await page.request.get(`${api}/api/health`)
  const health = await healthResponse.json()
  const docsResponse = await page.request.get(`${api}/docs`)
  await page.goto(ui, { waitUntil: 'domcontentloaded' })
  await page.getByRole('heading', { name: 'Incident command' }).waitFor()
  add('1. App and API startup', healthResponse.status() === 200 && docsResponse.status() === 200,
    { ui: page.url(), healthStatus: healthResponse.status(), docsStatus: docsResponse.status(), mode: health.mode, services: health.services })
  add('2. Navigation and channel previews',
    await page.locator('#operator-navigation').getByRole('button', { name: 'Report Accident' }).isVisible()
      && await page.getByText('Roadside hoardings').isVisible()
      && await page.getByText('Radio broadcast').isVisible()
      && await page.getByText('Mobile notifications').isVisible()
      && await page.getByText('Roadside speakers').isVisible(),
    { incidentReportsButton: true, fourChannelCards: true, allChannelsSimulation: await page.locator('.simulation-chip').isVisible() })

  await page.locator('#operator-navigation').getByRole('button', { name: 'Report Accident' }).click()
  const form = page.locator('form.report-modal')
  await page.getByRole('heading', { name: 'Report an incident' }).waitFor()
  const title = page.getByLabel('Incident title')
  const location = page.getByLabel('Location description')
  const description = page.getByLabel('What happened?')
  const lat = page.getByLabel('Incident latitude')
  const lng = page.getByLabel('Incident longitude')
  const destLat = page.getByLabel('Route destination latitude')
  const destLng = page.getByLabel('Route destination longitude')
  await page.getByRole('button', { name: 'Submit report' }).click()
  const requiredFieldsBlocked = !(await form.evaluate(element => element.checkValidity())) && reportRequests.length === 0
  const invalidRequiredFields = await form.locator(':invalid').count()
  await page.getByRole('button', { name: 'Fill built-in synthetic sample' }).click()
  const samplePin = await lat.inputValue() === '17.4012' && await lng.inputValue() === '78.4012'
    && (await location.inputValue()).includes('Synthetic')
  add('3. Required validation and synthetic sample helper', requiredFieldsBlocked && samplePin,
    { formStayedOpen: await form.isVisible(), invalidRequiredFields, reportPosts: reportRequests.length,
      samplePin: samplePin ? [await lat.inputValue(), await lng.inputValue()] : 'missing' })

  const reportInput = {
    title: `Synthetic judge flow ${new Date().toISOString()}`,
    location: 'Synthetic Junction, Hyderabad',
    description: 'Synthetic test report: two vehicles are stopped near the curb; injuries and lane closure are unverified.',
    lat: '17.4012', lng: '78.4012', destinationLat: '17.4250', destinationLng: '78.4730',
  }
  await title.fill(reportInput.title)
  await location.fill(reportInput.location)
  await description.fill(reportInput.description)
  await lat.fill(reportInput.lat)
  await lng.fill(reportInput.lng)
  await destLat.fill(reportInput.destinationLat)
  await destLng.fill(reportInput.destinationLng)
  const createResponsePromise = page.waitForResponse(response => response.url() === `${api}/api/reports` && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Submit report' }).click()
  const createResponse = await createResponsePromise
  const createdPayload = await createResponse.json()
  const incident = createdPayload.incident
  await page.getByRole('button', { name: new RegExp(reportInput.title) }).waitFor()
  const handoffNames = [...new Set(incident.trace.filter(step => step.kind === 'specialist handoff').map(step => step.agent))]
  const routeGate = incident.trace.find(step => step.kind === 'route authorization gate')
  const routeToolCalls = incident.trace.filter(step => step.kind.includes('google_routes.computeRoutes'))
  const reportPending = incident.status === 'needs_verification'
  const noGemini = incident.trace.filter(step => step.kind === 'specialist handoff')
    .every(step => step.state === 'blocked' && step.output.includes('credentials are not configured'))
  add('4. Synthetic public report intake', createResponse.status() === 201 && reportPending,
    { http: createResponse.status(), incidentId: incident.id, status: incident.status, severity: incident.severity,
      enteredLocation: incident.location, coordinates: [incident.lat, incident.lng], destination: [incident.destination_lat, incident.destination_lng] })
  add('5. Six-specialist trace and live AI status', handoffNames.length === 6 && noGemini,
    { specialists: handoffNames, modelCalls: 0, unavailableReason: 'Gemini/ADK credentials are not configured' })
  add('6. Routes authorization gate', routeGate?.state === 'blocked' && routeToolCalls.length === 0 && incident.routes.length === 0,
    { routeGate: routeGate?.output, routeToolCalls: routeToolCalls.length, routes: incident.routes })
  add('7. Pending UI row, marker and non-live map label',
    (await page.getByRole('button', { name: new RegExp(reportInput.title) }).innerText()).toLowerCase().includes('needs verification')
      && await page.locator('.incident-marker').isVisible()
      && await page.getByText(/SCHEMATIC.*NOT LIVE MAP/).isVisible(),
    { rowStatus: 'needs verification', marker: 'synthetic incident marker', map: 'schematic; not Google imagery' })
  const mapResponse = await page.request.get(`${api}/api/map/static?lat=${reportInput.lat}&lng=${reportInput.lng}`)
  const mapError = await mapResponse.json()
  add('8. Google Maps fallback', mapResponse.status() === 503 && mapError.detail.includes('not configured'),
    { http: mapResponse.status(), state: mapError.detail, browserMapSource: 'schematic fallback' })

  await page.getByRole('button', { name: /Agent team/ }).click()
  await page.waitForFunction(() => {
    const top = document.querySelector('#agent-team')?.getBoundingClientRect().top
    return top !== undefined && top >= 0 && top < innerHeight
  })
  const teamTop = await page.locator('#agent-team').evaluate(element => Math.round(element.getBoundingClientRect().top))
  add('9. Agent-team navigation', teamTop >= 0 && teamTop < 960, { sectionTopAfterNavigation: teamTop })

  await page.locator('#operator-navigation').getByRole('button', { name: 'Report Accident' }).click()
  const duplicateResponsePromise = page.waitForResponse(response => response.url() === `${api}/api/reports` && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Submit report' }).click()
  const duplicateResponse = await duplicateResponsePromise
  const duplicatePayload = await duplicateResponse.json()
  add('10. Exact-duplicate assistance', duplicateResponse.status() === 200 && duplicatePayload.duplicate === true
      && duplicatePayload.incident.duplicate_report_count === 1,
    { http: duplicateResponse.status(), duplicate: duplicatePayload.duplicate, duplicateReportCount: duplicatePayload.incident.duplicate_report_count,
      traceGate: duplicatePayload.incident.trace.at(-1).kind, noIndependentEvidenceAdded: duplicatePayload.incident.trace.at(-1).output.includes('independent_evidence_added": false') })

  const verificationButton = page.getByRole('button', { name: 'Verify incident' })
  const pin = page.getByRole('checkbox', { name: 'Confirm reported map pin' })
  const operatorSignInDisabled = await page.getByLabel('Operator email').isDisabled()
    && await page.getByLabel('Operator password').isDisabled()
    && await page.getByRole('button', { name: 'Sign in' }).isDisabled()
  const anonymousVerify = await page.request.post(`${api}/api/incidents/${incident.id}/verify`, { data: { confirm_reported_pin: true } })
  add('11. Traffic-police authentication and verification gate', operatorSignInDisabled && await verificationButton.isDisabled() && await pin.isDisabled() && anonymousVerify.status() === 401,
    { operatorSignInDisabled: true, verifyControlDisabled: true, pinConfirmationDisabled: true, anonymousApiStatus: anonymousVerify.status(), reason: (await anonymousVerify.json()).detail })

  const blockedApprovalButton = page.getByRole('button', { name: 'Review blocked' })
  const reviewBlockedInUi = await blockedApprovalButton.isDisabled()
    && await page.getByText(/Public incidents need traffic-police verification and a passing specialist\/safety review before approval/).isVisible()
  const publicApproval = await page.request.post(`${api}/api/incidents/${incident.id}/approve-alerts`, { data: { approved: true } })
  const approvalError = await publicApproval.json()
  add('12. Failed review blocks UI approval and public endpoint requires authorization', reviewBlockedInUi && publicApproval.status() === 401,
    { uiButtonDisabled: await blockedApprovalButton.isDisabled(), http: publicApproval.status(), reason: approvalError.detail, externalDispatch: false, authorizedUnverifiedStatusCoveredByBackendTests: 409 })

  const reportButton = page.getByRole('button', { name: /Run demo flow/ })
  const demoResponsePromise = page.waitForResponse(response => response.url() === `${api}/api/demo/run` && response.request().method() === 'POST')
  await reportButton.click()
  const demoResponse = await demoResponsePromise
  const demoPayload = await demoResponse.json()
  const demo = demoPayload.incident
  const demoSpecialists = demo.trace.filter(step => step.kind === 'specialist handoff')
  add('13. Synthetic end-to-end agent flow', demoResponse.status() === 201 && demo.source === 'synthetic_demo' && demoSpecialists.length === 6
      && demoSpecialists.every(step => step.state === 'simulated') && demo.routes.length === 0,
    { http: demoResponse.status(), status: demo.status, source: demo.source, specialistCount: demoSpecialists.length,
      specialistStates: [...new Set(demoSpecialists.map(step => step.state))], routeGate: 'blocked; no Routes call' })

  const previewNames = ['Roadside hoardings', 'Radio broadcast', 'Mobile notifications', 'Roadside speakers']
  const mapButton = page.getByRole('button', { name: /Traffic map · status only/ })
  await mapButton.click()
  const mapNavigation = await page.locator('#incident-map').isVisible()
  const liveTrafficButtonCount = await page.getByRole('button', { name: /Live Traffic/i }).count()
  const channelVisibility = await Promise.all(previewNames.map(name => page.getByText(name, { exact: true }).isVisible()))
  await page.getByRole('button', { name: 'Play local speaker preview' }).click()
  const speechPreview = await page.getByText('Browser speech preview only. Nothing was broadcast.').isVisible()
    && (await page.evaluate(() => window.__roadguardSpeechTexts || [])).some(text => text.includes('traffic incident') || text.includes('incident report'))
  add('14. Traffic map status and speaker preview', mapNavigation && liveTrafficButtonCount === 0 && channelVisibility.every(Boolean) && speechPreview,
    { mapNavigation: 'opens clearly labeled schematic/loaded map status surface', liveTraffic: 'not claimed or fabricated',
      channels: previewNames.map(name => ({ name, state: 'simulation preview' })), speechPreview: 'mocked browser speech API received text; no audio or broadcast in test' })

  const demoApprovalPromise = page.waitForResponse(response => response.url().includes(`/api/incidents/${demo.id}/approve-alerts`) && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Review & approve' }).click()
  const demoApproval = await demoApprovalPromise
  const demoApprovalPayload = await demoApproval.json()
  add('15. Human demo approval never publishes', demoApproval.status() === 200 && demoApprovalPayload.published === false
      && demoApprovalPayload.channels === 'simulation_only',
    { http: demoApproval.status(), published: demoApprovalPayload.published, channels: demoApprovalPayload.channels,
      externalDispatch: demoApprovalPayload.incident.external_dispatch })

  const resolutionPromise = page.waitForResponse(response => response.url().endsWith(`/api/incidents/${demo.id}/resolve`) && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Resolve' }).click()
  const resolution = await resolutionPromise
  const resolutionPayload = await resolution.json()
  add('16. Demo resolution and replay', resolution.status() === 200 && resolutionPayload.resolved
      && resolutionPayload.incident.status === 'resolved' && resolutionPayload.incident.alert_state === 'approved_simulated'
      && resolutionPayload.incident.external_dispatch === 'not_configured',
    { http: resolution.status(), status: resolutionPayload.incident.status,
      alertState: resolutionPayload.incident.alert_state, externalDispatch: resolutionPayload.incident.external_dispatch,
      outdatedExternalAlerts: 'none exist to update or cancel; no channel was published' })
  const replayResponse = await page.request.post(`${api}/api/incidents/${demo.id}/resolve`, { data: { resolution_note: 'Synthetic incident resolved for demo.' } })
  const replay = await replayResponse.json()
  add('17. Resolution replay idempotency', replayResponse.status() === 200 && replay.replayed === true,
    { http: replayResponse.status(), replayed: replay.replayed })
  const expectedUnauthorizedConsoleOnly = consoleErrors.every(message => message.includes('401'))
  add('18. Browser/network hygiene', pageErrors.length === 0 && expectedUnauthorizedConsoleOnly && externalRequests.length === 0,
    { pageErrors, expectedUnauthorizedConsoleErrors: consoleErrors, externalRequests })

  console.log(JSON.stringify({ result: 'PASS', ui, api, realLocalFastApi: true, isolatedSQLite, credentials: 'all cloud credentials blank', outboundExternalRequests: externalRequests.length, checks }, null, 2))
} finally {
  await browser.close()
}
