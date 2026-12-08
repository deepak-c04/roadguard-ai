import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'

const execFileAsync = promisify(execFile)
const localOrigin = 'http://127.0.0.1:18736'
const recordings = 'work/demo-recording'
const recordLocalOllama = process.env.ROADGUARD_RECORD_LOCAL_OLLAMA === 'true'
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

await caption(recordLocalOllama
  ? 'ROADGUARD AI  ·  LOCAL OLLAMA WALKTHROUGH  ·  ONE SYNTHETIC INFERENCE  ·  NO REMOTE AI'
  : 'ROADGUARD AI  ·  LOCAL WALKTHROUGH  ·  SYNTHETIC DATA  ·  NO CREDENTIALS OR EXTERNAL CALLS')
await pause(14000)

await caption('1 / HONEST INTAKE  ·  A local synthetic report shows unavailable AI as unavailable; no generated result is invented.')
await page.locator('#operator-navigation').getByRole('button', { name: 'Report Accident' }).click()
await page.getByPlaceholder('e.g. Two-car collision').fill('Synthetic demo road incident')
await page.getByPlaceholder('Street, landmark or junction').fill('Tank Bund Road, Hyderabad')
await page.getByPlaceholder('Describe what you observed. Avoid assumptions.').fill('Synthetic report: vehicles stopped near the curb. No injury or lane closure has been verified.')
await page.getByLabel('Incident latitude').fill('17.4012')
await page.getByLabel('Incident longitude').fill('78.4012')
const reportResponsePromise = page.waitForResponse(r => r.url().endsWith('/api/reports') && r.request().method() === 'POST')
await page.getByRole('button', { name: /Submit report/ }).click()
const reportResponse = await reportResponsePromise
const report = await reportResponse.json()
if (reportResponse.status() !== 201 || report.incident.mode !== 'live_services_unavailable') throw new Error('Unconfigured live report did not fail honestly')
await page.getByText('Synthetic demo road incident', { exact: true }).first().waitFor({ timeout: 5000 })
await caption('Gemini is not configured. The trace marks live analysis unavailable; the synthetic report remains an unverified public claim.')
await pause(14000)

await caption('2 / REPLAY SAFETY  ·  An exact repeat reuses the same incident and is not counted as independent corroboration.')
await page.locator('#operator-navigation').getByRole('button', { name: 'Report Accident' }).click()
const duplicateResponsePromise = page.waitForResponse(r => r.url().endsWith('/api/reports') && r.request().method() === 'POST')
await page.getByRole('button', { name: /Submit report/ }).click()
const duplicateResponse = await duplicateResponsePromise
const duplicate = await duplicateResponse.json()
if (duplicateResponse.status() !== 200 || duplicate.duplicate !== true || duplicate.incident.id !== report.incident.id) throw new Error('Duplicate report was not idempotently reused')
await page.getByText(/Exact duplicate matched/).waitFor({ state: 'visible' })
await pause(15000)
const demoResponsePromise = page.waitForResponse(r => r.url().endsWith('/api/demo/run') && r.request().method() === 'POST', { timeout: 120000 })
await page.getByRole('button', { name: /Run demo flow/ }).click()
const demoResponse = await demoResponsePromise
const demo = await demoResponse.json()
await page.getByText('Two-vehicle collision', { exact: true }).first().waitFor({ timeout: 120000 })
if (recordLocalOllama) {
  if (demoResponse.status() !== 201 || demo.incident.mode !== 'local_ai_synthetic_demo') throw new Error(`One local Ollama call did not complete safely: ${demo.incident.mode}`)
  await page.getByText('LOCAL AI · QWEN3.5:9B · SYNTHETIC', { exact: true }).waitFor({ state: 'visible', timeout: 10000 })
  await caption('One real qwen3.5:9b call analyzed the bundled sample. The other five handoffs are deterministic; officer review is still required.')
} else {
  await caption('No live AI configured. The built-in synthetic demo is clearly marked as deterministic simulation.')
}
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
await caption(recordLocalOllama
  ? 'ROADGUARD AI  ·  63 backend tests  ·  ONE LOCAL INFERENCE  ·  no Maps, Firebase, traffic feed or alert dispatch shown.'
  : 'ROADGUARD AI  ·  63 backend tests  ·  no live Gemini, Maps, Firebase, traffic feed, hosted inference or alert dispatch shown.')
await pause(15000)
if (errors.length) throw new Error(`Browser errors: ${errors.join('; ')}`)
if (externalRequests.length) throw new Error(`Non-local requests occurred: ${externalRequests.join('; ')}`)
const video = page.video()
await context.close()
const webmPath = `${recordings}/roadguard-current-demo.webm`
await video.saveAs(webmPath)
await browser.close()
const outputPath = `${recordings}/roadguard-demo-deterministic.mp4`
await execFileAsync('ffmpeg', ['-y', '-i', webmPath, '-an', '-c:v', 'libx264', '-preset', 'medium', '-crf', '21', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', outputPath])
console.log(JSON.stringify({ video: outputPath, source: webmPath, title: await page.title().catch(() => 'RoadGuard AI | Incident Command'), pageErrors: errors, externalRequests }, null, 2))
