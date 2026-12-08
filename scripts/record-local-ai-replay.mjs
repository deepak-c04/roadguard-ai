import fs from 'node:fs/promises'
import { chromium } from 'playwright'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'

const execFileAsync = promisify(execFile)
const base = process.env.ROADGUARD_API ?? 'http://127.0.0.1:18738'
const outputDir = 'work/local-ai-evidence'
await fs.mkdir(outputDir, { recursive: true })

const browser = await chromium.launch({ headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' })
const context = await browser.newContext({
  viewport: { width: 1440, height: 960 },
  deviceScaleFactor: 1,
  recordVideo: { dir: outputDir, size: { width: 1440, height: 960 } },
})
const page = await context.newPage()
page.setDefaultTimeout(10000)
const pageErrors = []
const nonLocalRequests = []
const mutations = []
page.on('pageerror', error => pageErrors.push(error.message))
page.on('request', request => {
  if (new URL(request.url()).origin !== base) nonLocalRequests.push(new URL(request.url()).origin)
  if (request.method() !== 'GET') mutations.push(`${request.method()} ${new URL(request.url()).pathname}`)
})

const service = await page.goto(base, { waitUntil: 'networkidle' })
if (service?.status() !== 200) throw new Error(`Local replay UI returned ${service?.status()}`)
await page.locator('#feature-availability-title').waitFor({ state: 'visible' })
const listResponse = await page.request.get(`${base}/api/incidents`)
if (listResponse.status() !== 200) throw new Error('Could not read the saved synthetic incident')
const { incidents } = await listResponse.json()
const incident = incidents.find(item => item.source === 'synthetic_demo' && item.mode === 'local_ai_synthetic_demo')
if (!incident) throw new Error('No previously saved successful local inference is available for read-only replay')
const ollamaCalls = incident.trace.filter(step => step.kind === 'tool call · ollama.chat' && step.state === 'done')
if (ollamaCalls.length !== 1 || JSON.parse(ollamaCalls[0].output).inference_count !== 1) throw new Error('Saved synthetic trace does not show exactly one completed Ollama call')
if (incident.verification !== 'unverified' || incident.routes.length) throw new Error('Saved incident unexpectedly passed verification or contains routes')
if (incident.trace.some(step => step.kind.includes('google_routes'))) throw new Error('Saved trace unexpectedly contains a Routes tool call')

await page.evaluate(() => {
  const caption = document.createElement('div')
  caption.id = 'replay-caption'
  caption.style.cssText = 'position:fixed;z-index:9999;left:50%;bottom:14px;transform:translateX(-50%);width:max-content;max-width:88vw;background:rgba(4,17,23,.97);border:1px solid #32705d;border-radius:9px;padding:12px 18px;color:#d9eee5;font:14px/1.45 Inter,system-ui,sans-serif;box-shadow:0 8px 24px #0007;text-align:center'
  document.body.appendChild(caption)
})
const caption = value => page.locator('#replay-caption').evaluate((el, text) => { el.textContent = text }, value)
const pause = ms => page.waitForTimeout(ms)

await caption('ROADGUARD AI · STORED RESULT REPLAY · ONE SUCCESSFUL QWEN CALL · SYNTHETIC DATA ONLY')
await pause(12000)
await caption('The shown result came from one local qwen3.5:9b call on the built-in sample. This capture is read-only; it sends no model request.')
await pause(22000)

const featureCards = page.locator('.feature-card')
if (await featureCards.count() !== 9) throw new Error('Expected all nine feature cards')
const analysisCard = featureCards.filter({ hasText: 'Six-agent analysis' })
if (!(await analysisCard.innerText()).includes('1 local inference')) throw new Error('AI feature card does not show the recorded local result')
await caption('FEATURE STATUS · Nine features stay visible. Police, Maps and Firebase remain unavailable or gated in this environment.')
await pause(18000)

await analysisCard.getByRole('button').click()
await page.locator('#police-dashboard').scrollIntoViewIfNeeded()
await page.getByText('LOCAL AI · QWEN3.5:9B · SYNTHETIC', { exact: true }).waitFor({ state: 'visible' })
await caption('ANALYSIS · The stored synthetic incident is still UNVERIFIED. Its model result requires human review.')
await pause(18000)

const firstStep = page.locator('.timeline-step').first()
await firstStep.scrollIntoViewIfNeeded()
await firstStep.locator('details summary').click()
await caption('TRACE · The tool record shows one completed local call, bounded output, and its registered synthetic evidence source.')
await pause(22000)

const handoff = page.locator('.timeline-step').filter({ hasText: 'Verification Assistant' }).first()
await handoff.scrollIntoViewIfNeeded()
await handoff.locator('details summary').click()
await caption('HANDOFFS · Verification, traffic impact, routing, alerts and resolution follow-ups are deterministic and labeled simulated.')
await pause(20000)

await page.locator('#agent-team').scrollIntoViewIfNeeded()
await caption('SIX SPECIALISTS · One Qwen analysis, five simulated follow-ups. The officer gate remains closed without Firebase authorization.')
await pause(22000)

const routeGate = page.locator('.timeline-step').filter({ hasText: 'route authorization gate' })
await routeGate.scrollIntoViewIfNeeded()
await routeGate.locator('details summary').click()
await caption('ROUTES · No police verification means no Google Routes request and zero route options.')
await pause(18000)

await page.locator('#incident-map').scrollIntoViewIfNeeded()
await caption('MAP · This is a clearly labeled schematic, not Google Maps imagery or live traffic.')
await pause(16000)

await page.locator('#alert-approvals').scrollIntoViewIfNeeded()
await caption('ALERTS · Hoardings, radio, mobile and speakers are preview simulations. No official alert was published.')
await pause(20000)

await page.locator('#police-review').scrollIntoViewIfNeeded()
await caption('HUMAN CONTROL · Firebase is not configured. Verification controls are disabled; the incident remains UNVERIFIED.')
await pause(16000)

await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' }))
await caption('ROADGUARD AI · One successful local synthetic inference · no route request · no alert dispatch · no call during this replay.')
await pause(16000)

if (pageErrors.length) throw new Error(`Browser errors: ${pageErrors.join('; ')}`)
if (nonLocalRequests.length) throw new Error(`Non-local requests: ${nonLocalRequests.join(', ')}`)
if (mutations.length) throw new Error(`Unexpected write requests: ${mutations.join(', ')}`)
const video = page.video()
const title = await page.title()
await context.close()
const webmPath = `${outputDir}/roadguard-local-ai-replay.webm`
await video.saveAs(webmPath)
await browser.close()
const mp4Path = `${outputDir}/roadguard-local-ai-replay.mp4`
await execFileAsync('ffmpeg', ['-y', '-i', webmPath, '-an', '-c:v', 'libx264', '-preset', 'medium', '-crf', '21', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', mp4Path])
console.log(JSON.stringify({
  video: mp4Path,
  title,
  savedIncident: incident.id,
  model: JSON.parse(ollamaCalls[0].output).model,
  recordedInferenceCount: 1,
  inferenceRequestsDuringCapture: 0,
  mutations,
  pageErrors,
  nonLocalRequests,
}, null, 2))
