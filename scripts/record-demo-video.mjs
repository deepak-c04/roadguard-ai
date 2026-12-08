import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'

const execFileAsync = promisify(execFile)
const localOrigin = 'http://127.0.0.1:18736'
const recordings = 'work/demo-recording'
await mkdir(recordings, { recursive: true })
await mkdir('outputs', { recursive: true })
const browser = await chromium.launch({ headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' })
const context = await browser.newContext({
  viewport: { width: 1440, height: 960 }, deviceScaleFactor: 1,
  recordVideo: { dir: recordings, size: { width: 1440, height: 960 } },
})
const page = await context.newPage()
const errors = []
const externalRequests = []
page.on('pageerror', error => errors.push(error.message))
page.on('request', request => {
  if (new URL(request.url()).origin !== localOrigin) externalRequests.push(request.url())
})
const response = await page.goto(`${localOrigin}/`, { waitUntil: 'networkidle' })
if (response?.status() !== 200) throw new Error(`Local app returned ${response?.status()}`)
await page.evaluate(() => {
  const caption = document.createElement('div')
  caption.id = 'demo-caption'
  caption.style.cssText = 'position:fixed;z-index:9999;left:50%;bottom:14px;transform:translateX(-50%);width:max-content;max-width:88vw;background:rgba(4,17,23,.96);border:1px solid #32705d;border-radius:9px;padding:12px 18px;color:#d9eee5;font:14px/1.45 Inter,system-ui,sans-serif;box-shadow:0 8px 24px #0007;text-align:center'
  document.body.appendChild(caption)
})
const caption = text => page.locator('#demo-caption').evaluate((el, value) => { el.textContent = value }, text)
const pause = ms => page.waitForTimeout(ms)
const scrollTop = () => page.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' }))

await caption('ROADGUARD AI  ·  LOCAL WALKTHROUGH  ·  SYNTHETIC DATA  ·  NO CREDENTIALS OR EXTERNAL CALLS')
await pause(14000)

await caption('1 / HONEST INTAKE  ·  A local synthetic report shows unavailable AI as unavailable; no generated result is invented.')
await page.getByRole('button', { name: /Report incident/ }).click()
await page.getByPlaceholder('e.g. Two-car collision').fill('Synthetic demo road incident')
await page.getByPlaceholder('Street, landmark or junction').fill('Tank Bund Road, Hyderabad')
await page.getByPlaceholder('Describe what you observed. Avoid assumptions.').fill('Synthetic report: vehicles stopped near the curb. No injury or lane closure has been verified.')
const reportResponsePromise = page.waitForResponse(r => r.url().endsWith('/api/reports') && r.request().method() === 'POST')
await page.getByRole('button', { name: /Submit report/ }).click()
const reportResponse = await reportResponsePromise
const report = await reportResponse.json()
if (reportResponse.status() !== 201 || report.incident.mode !== 'live_services_unavailable') throw new Error('Unconfigured live report did not fail honestly')
await page.getByText('Synthetic demo road incident', { exact: true }).first().waitFor({ timeout: 5000 })
await caption('Gemini is not configured. The trace marks live analysis unavailable; the synthetic report remains an unverified public claim.')
await pause(14000)

await caption('2 / REPLAY SAFETY  ·  An exact repeat reuses the same incident and is not counted as independent corroboration.')
await page.getByRole('button', { name: /Report incident/ }).click()
const duplicateResponsePromise = page.waitForResponse(r => r.url().endsWith('/api/reports') && r.request().method() === 'POST')
await page.getByRole('button', { name: /Submit report/ }).click()
const duplicateResponse = await duplicateResponsePromise
const duplicate = await duplicateResponse.json()
if (duplicateResponse.status() !== 200 || duplicate.duplicate !== true || duplicate.incident.id !== report.incident.id) throw new Error('Duplicate report was not idempotently reused')
await page.getByText(/Exact duplicate matched/).waitFor({ state: 'visible' })
await pause(15000)
await page.getByRole('button', { name: /Run demo flow/ }).click()
await page.getByText('Two-vehicle collision', { exact: true }).first().waitFor({ timeout: 8000 })
await pause(18000)

await caption('3 / SIX SPECIALISTS  ·  Expand the trace to inspect handoffs, plan, input/output, observation and source evidence.')
const names = ['Accident Report Analyzer', 'Verification Assistant', 'Traffic Impact Analyzer', 'Alternative Route Planner', 'Alert Coordinator', 'Incident Resolution Agent']
for (const name of names) {
  if (!(await page.locator('.timeline-step .step-top b', { hasText: name }).count())) throw new Error(`Missing specialist ${name}`)
}
await page.locator('.timeline-step details').first().locator('summary').click()
await pause(18000)
await page.locator('.timeline').evaluate(el => { el.scrollTop = el.scrollHeight })
await pause(14000)

await caption('4 / FAIL-CLOSED ROUTING  ·  Police verification is absent, so Google Routes was not called and no diversion was fabricated.')
const routeGate = page.locator('.timeline-step').filter({ hasText: 'route authorization gate' })
await routeGate.scrollIntoViewIfNeeded()
await routeGate.locator('details summary').click()
await pause(18000)
await page.locator('.map-card').scrollIntoViewIfNeeded()
await caption('Service status is local/demo. The schematic is not Google Maps imagery; Maps and Routes credentials are absent.')
await pause(14000)

await page.locator('.channels-panel').scrollIntoViewIfNeeded()
await caption('5 / HUMAN CONTROL  ·  Hoardings, radio, mobile alerts and roadside speakers are simulation previews only.')
await pause(16000)
const approvalResponsePromise = page.waitForResponse(r => r.url().includes('/approve-alerts') && r.request().method() === 'POST')
await page.getByRole('button', { name: /Review & approve/ }).click()
const approvalResponse = await approvalResponsePromise
const approval = await approvalResponse.json()
if (approvalResponse.status() !== 200 || approval.published !== false || approval.channels !== 'simulation_only') throw new Error('Approval escaped simulation-only mode')
await page.locator('.approval-row b', { hasText: 'Human approval recorded' }).waitFor({ timeout: 5000 })
await pause(16000)

await caption('6 / RESOLUTION  ·  A human resolution action is logged once; replaying it does not change the original record.')
const resolutionResponsePromise = page.waitForResponse(r => r.url().endsWith('/resolve') && r.request().method() === 'POST')
await page.locator('.resolve-inline').click()
const resolutionResponse = await resolutionResponsePromise
const resolution = await resolutionResponse.json()
if (resolutionResponse.status() !== 200 || resolution.resolved !== true || resolution.replayed !== false) throw new Error('Resolution action did not record once')
await pause(16000)

await scrollTop()
await caption('ROADGUARD AI  ·  41 local tests  ·  no live Gemini, Maps, Firebase, traffic feed, hosted deployment or alert dispatch shown.')
await pause(15000)
if (errors.length) throw new Error(`Browser errors: ${errors.join('; ')}`)
if (externalRequests.length) throw new Error(`Non-local requests occurred: ${externalRequests.join('; ')}`)
const video = page.video()
await context.close()
const webmPath = `${recordings}/roadguard-current-demo.webm`
await video.saveAs(webmPath)
await browser.close()
await execFileAsync('ffmpeg', ['-y', '-i', webmPath, '-an', '-c:v', 'libx264', '-preset', 'medium', '-crf', '21', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', 'outputs/roadguard-demo.mp4'])
console.log(JSON.stringify({ video: 'outputs/roadguard-demo.mp4', source: webmPath, title: await page.title().catch(() => 'RoadGuard AI | Incident Command'), pageErrors: errors, externalRequests }, null, 2))
