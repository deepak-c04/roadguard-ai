import fs from 'node:fs/promises'
import { chromium } from 'playwright'

const base = 'http://127.0.0.1:18732'
const out = 'work/hosted-mode-smoke'
await fs.mkdir(out, { recursive: true })
const browser = await chromium.launch({ headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' })
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 })
const pageErrors = []
const deniedExternalOrigins = []
page.on('pageerror', error => pageErrors.push(error.message))
await page.route('**/*', async route => {
  const url = new URL(route.request().url())
  if (url.origin !== base) {
    deniedExternalOrigins.push(url.origin)
    await route.abort()
    return
  }
  await route.continue()
})

await page.route(`${base}/api/health`, route => route.fulfill({
  status: 200,
  contentType: 'application/json',
  body: JSON.stringify({
    ok: true, mode: 'demo', hosted: true,
    services: { gemini: false, vercel_ai_gateway: true, local_ollama: false, maps: false, routes: false, firebase: true, firebase_auth_login: true },
  }),
}))
await page.goto(base, { waitUntil: 'networkidle' })
const overviewStatus = page.locator('.page-heading .eyebrow')
await overviewStatus.waitFor({ state: 'visible' })
if (!/HOSTED DEMO · PARTIAL SERVICES CONFIGURED · CALLS UNVERIFIED/.test(await overviewStatus.innerText())) {
  throw new Error(`Overview status did not reflect partial configuration: ${await overviewStatus.innerText()}`)
}
const initialRoutesCard = page.locator('#feature-availability .feature-card').filter({ has: page.getByText('Alternative routes', { exact: true }) })
if (!/Routes key missing/.test(await initialRoutesCard.innerText()) || /Maps key missing/.test(await initialRoutesCard.innerText())) {
  throw new Error(`Routes status must refer to the Routes key: ${await initialRoutesCard.innerText()}`)
}
await page.unroute(`${base}/api/health`)

const response = await page.goto(base, { waitUntil: 'networkidle' })
if (!/HOSTED DEMO · SERVICES NOT CONFIGURED/.test(await page.locator('.page-heading .eyebrow').innerText())) {
  throw new Error('Overview status did not reflect the credential-cleared mock environment')
}
await page.route(`${base}/api/health`, route => route.fulfill({
  status: 200,
  contentType: 'application/json',
  body: JSON.stringify({
    ok: true, mode: 'demo', hosted: true,
    services: { gemini: false, vercel_ai_gateway: false, local_ollama: false, maps: false, routes: true, firebase: false, firebase_auth_login: false },
  }),
}))
await page.reload({ waitUntil: 'networkidle' })
const demoRoutesCard = page.locator('#feature-availability .feature-card').filter({ has: page.getByText('Alternative routes', { exact: true }) })
if (/Routes key missing/.test(await demoRoutesCard.innerText())) throw new Error('A configured Routes key was incorrectly reported missing when Static Maps is unset')
const staticMapCard = page.locator('#feature-availability .feature-card').filter({ has: page.getByText('Traffic map', { exact: true }) })
if (!/Schematic · not live/.test(await staticMapCard.innerText())) throw new Error('Static imagery fallback must remain a labeled schematic without GOOGLE_MAPS_API_KEY')
await page.unroute(`${base}/api/health`)
const privacy = page.locator('.hosted-demo-notice')
await privacy.waitFor({ state: 'visible' })
const featureNames = [
  'Accident report intake', 'Six-agent analysis', 'Police verify / reject',
  'Traffic map', 'Alternative routes', 'Alert channels', 'Incident resolution',
  'Duplicate assistance', 'Incident records / API',
]
const featureCards = page.locator('#feature-availability .feature-card')
if (await featureCards.count() !== featureNames.length) throw new Error(`Expected ${featureNames.length} visible feature cards, got ${await featureCards.count()}`)
for (const name of featureNames) {
  const card = featureCards.filter({ has: page.getByText(name, { exact: true }) })
  if (await card.count() !== 1 || !(await card.isVisible())) throw new Error(`Feature is missing or hidden: ${name}`)
  if (!(await card.locator('button').isVisible())) throw new Error(`Feature has no visible navigation/status action: ${name}`)
}
if (!(await featureCards.filter({ hasText: 'schematic; it is not Google imagery or live traffic' }).count())) throw new Error('Map card does not explain that the fallback is schematic')
await featureCards.filter({ has: page.getByText('Accident report intake', { exact: true }) }).getByRole('button').click()
await page.getByText('Hosted intake is disabled. Use the built-in synthetic demo only.').waitFor({ state: 'visible' })
const featureTargets = [
  ['Six-agent analysis', '#police-dashboard'], ['Police verify / reject', '#police-dashboard'],
  ['Traffic map', '#incident-map'], ['Alternative routes', '#incident-map'],
  ['Alert channels', '#alert-approvals'], ['Incident resolution', '#police-dashboard'],
]
for (const [name, selector] of featureTargets) {
  const card = featureCards.filter({ has: page.getByText(name, { exact: true }) })
  await card.getByRole('button').click()
  await page.waitForFunction(target => {
    const element = document.querySelector(target)
    const rect = element?.getBoundingClientRect()
    return !!rect && rect.bottom > 0 && rect.top < innerHeight
  }, selector)
}
await featureCards.filter({ has: page.getByText('Duplicate assistance', { exact: true }) }).getByRole('button').click()
await page.getByText('Hosted intake is disabled. Use the built-in synthetic demo only.').waitFor({ state: 'visible' })
const recordsResponse = page.waitForResponse(response => response.url().endsWith('/api/incidents') && response.request().method() === 'GET')
await featureCards.filter({ has: page.getByText('Incident records / API', { exact: true }) }).getByRole('button').click()
if ((await recordsResponse).status() !== 200) throw new Error('Incident records refresh did not reach the local smoke API')
const privacyText = await privacy.innerText()
if (!privacyText.includes('scripted simulation') || !privacyText.includes('logs prompts and outputs')) throw new Error('Hosted AI/simulation disclosure missing')
const reportButton = page.getByRole('button', { name: /Report intake disabled/ }).first()
if (!(await reportButton.isDisabled())) throw new Error('Hosted report button is not disabled')
await page.getByRole('button', { name: 'Report Accident' }).click()
await page.getByText('Hosted intake is disabled. Use the built-in synthetic demo only.').waitFor({ state: 'visible' })
if (await page.locator('.report-modal').count()) throw new Error('Report modal opened in hosted mode')
const reportResponse = await page.evaluate(async () => {
  const result = await fetch('/api/reports', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title: 'Synthetic smoke report', location: 'Synthetic test junction', description: 'Synthetic browser smoke only.', lat: 17.4, lng: 78.4 }),
  })
  return { status: result.status, detail: (await result.json()).detail }
})
if (reportResponse.status !== 403) throw new Error(`Hosted report endpoint returned ${reportResponse.status}, expected 403`)

await page.getByRole('button', { name: /Run scripted simulation/ }).click()
await page.getByText('Two-vehicle collision', { exact: true }).first().waitFor({ timeout: 10000 })
await page.getByText('DEMO SIMULATION', { exact: true }).waitFor({ state: 'visible' })
const specialistNames = [
  'Accident Report Analyzer', 'Verification Assistant', 'Traffic Impact Analyzer',
  'Alternative Route Planner', 'Alert Coordinator', 'Incident Resolution Agent',
]
const trace = await page.locator('.timeline-step').evaluateAll(nodes => nodes.map(node => ({
  agent: node.querySelector('.step-top b')?.textContent?.trim() ?? '',
  kind: node.querySelector('.step-kind')?.textContent?.trim() ?? '',
  state: node.querySelector('.step-icon')?.className ?? '',
  text: node.innerText,
})))
const specialistSteps = trace.filter(step => step.kind === 'specialist handoff')
for (const name of specialistNames) {
  if (!specialistSteps.some(step => step.agent === name)) throw new Error(`Missing specialist in trace: ${name}`)
}
if (specialistSteps.length !== 6) throw new Error(`Expected six handoffs, saw ${specialistSteps.length}`)
if (!specialistSteps.every(step => step.text.includes('Scripted synthetic simulation only') && step.state.includes('simulated'))) throw new Error('Scripted specialist steps were not clearly labeled')
if (deniedExternalOrigins.length) throw new Error(`Scripted hosted simulation made external requests: ${deniedExternalOrigins.join(', ')}`)
const persistenceTrace = trace.find(step => step.kind.startsWith('tool call · persist'))
if (!persistenceTrace?.text.includes('Local in-memory persistence mock')) throw new Error('Database mock was not clearly labeled')
const pinConfirmation = page.getByLabel('Confirm reported map pin')
if (!(await pinConfirmation.isVisible()) || !(await pinConfirmation.isDisabled())) throw new Error('Pin confirmation should be visible and disabled without Firebase authority')
if (!(await page.getByLabel('Operator email').isDisabled()) || !(await page.getByLabel('Operator password').isDisabled()) || !(await page.getByRole('button', { name: 'Sign in' }).isDisabled())) throw new Error('Operator sign-in must be disabled without Firebase credentials')
const approveResponsePromise = page.waitForResponse(response => response.url().includes('/approve-alerts') && response.request().method() === 'POST')
await page.getByRole('button', { name: /Review & approve/ }).click()
const approveResponse = await approveResponsePromise
const approval = await approveResponse.json()
if (approveResponse.status() !== 200 || approval.published !== false || approval.channels !== 'simulation_only') throw new Error('Demo approval did not remain simulation-only')
await page.locator('.approval-row b', { hasText: 'Human approval recorded' }).waitFor({ timeout: 5000 })
const resolveResponsePromise = page.waitForResponse(response => response.url().includes('/resolve') && response.request().method() === 'POST')
await page.locator('.resolve-inline').click()
const resolveResponse = await resolveResponsePromise
const resolution = await resolveResponse.json()
if (resolveResponse.status() !== 200 || resolution.resolved !== true) throw new Error('Synthetic resolution was not recorded')
const desktopWidth = await page.evaluate(() => ({ viewport: innerWidth, document: document.documentElement.scrollWidth }))
if (desktopWidth.document > desktopWidth.viewport) throw new Error(`Desktop horizontal overflow: ${JSON.stringify(desktopWidth)}`)
await page.screenshot({ path: `${out}/desktop.png`, fullPage: true })

await page.setViewportSize({ width: 390, height: 844 })
await page.waitForTimeout(150)
const mobileWidth = await page.evaluate(() => ({ viewport: innerWidth, document: document.documentElement.scrollWidth }))
if (mobileWidth.document > mobileWidth.viewport) throw new Error(`390px horizontal overflow: ${JSON.stringify(mobileWidth)}`)
if (!(await page.locator('.hosted-demo-notice').isVisible())) throw new Error('Hosted privacy notice missing at mobile width')
if (!(await page.locator('.workflow-panel').isVisible())) throw new Error('Specialist trace is not visible at mobile width')
const lastSpecialistStep = page.locator('.timeline-step').filter({ has: page.locator('.step-top b', { hasText: 'Incident Resolution Agent' }) })
await lastSpecialistStep.scrollIntoViewIfNeeded()
if (!(await lastSpecialistStep.isVisible())) throw new Error('Sixth specialist is not reachable in the mobile trace')
await page.screenshot({ path: `${out}/mobile-390.png`, fullPage: true })
if (pageErrors.length) throw new Error(`Browser page errors: ${JSON.stringify(pageErrors)}`)
if (deniedExternalOrigins.length) throw new Error(`External requests were attempted: ${JSON.stringify(deniedExternalOrigins)}`)

console.log(JSON.stringify({
  status: response.status(), title: await page.title(), hostedDisclosure: true,
  visibleFeatureCards: featureNames,
  reportButtonDisabled: await reportButton.isDisabled(), reportApiStatus: reportResponse.status,
  specialists: specialistSteps.map(step => step.agent), aiAdapter: 'mocked; trace labels simulation',
  databaseAdapter: 'in-memory mock; trace labels simulation', approvalPublished: approval.published,
  resolutionRecorded: resolution.resolved, pinConfirmation: 'visible; disabled without Firebase', desktopWidth, mobileWidth,
  pageErrors, deniedExternalOrigins, screenshots: [`${out}/desktop.png`, `${out}/mobile-390.png`],
}, null, 2))
await browser.close()
