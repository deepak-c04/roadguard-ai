import { spawn } from 'node:child_process'
import { setTimeout as delay } from 'node:timers/promises'
import { chromium } from 'playwright'

const port = Number(process.env.ROADGUARD_UI_SMOKE_PORT || 5184)
const origin = `http://127.0.0.1:${port}`
const apiOrigin = 'http://localhost:8000'
const vitePath = new URL('../node_modules/vite/bin/vite.js', import.meta.url).pathname
const server = spawn(process.execPath, [vitePath, '--host', '127.0.0.1', '--port', String(port), '--strictPort'], {
  cwd: new URL('..', import.meta.url),
  stdio: ['ignore', 'pipe', 'pipe'],
})
let serverOutput = ''
server.stdout.on('data', chunk => { serverOutput += chunk.toString() })
server.stderr.on('data', chunk => { serverOutput += chunk.toString() })

let browser
const pageErrors = []
const externalRequests = []
let approvalCalls = 0
const incidents = [
  {
    id: 'failed-review-sample', title: 'Failed Review Sample', location: 'Synthetic Test Junction',
    description: 'Synthetic only', severity: 'High', status: 'needs_verification', source: 'public_report',
    created_at: new Date().toISOString(), lat: 17.4, lng: 78.4, routes: [], alert_state: 'pending',
    mode: 'live_ai_synthetic_demo', verification: 'verified',
    trace: [{ id: 'failed-step', agent: 'Accident Report Analyzer', kind: 'specialist handoff', input: 'Synthetic fixture', output: '', observation: 'Hosted AI request failed (502); downstream stopped.', state: 'blocked', at: new Date().toISOString() }],
  },
  {
    id: 'passing-synthetic-demo', title: 'Passing Synthetic Demo', location: 'Synthetic Demo Junction',
    description: 'Synthetic only', severity: 'Medium', status: 'awaiting_review', source: 'synthetic_demo',
    created_at: new Date().toISOString(), lat: 17.41, lng: 78.41, routes: [], alert_state: null,
    mode: 'demo_simulation', verification: 'unverified',
    trace: [{ id: 'demo-review-gate', agent: 'Human Safety Review Loop', kind: 'review loop · pass 1/1', input: 'Synthetic demo', output: '{"ready_for_human_review":false}', observation: 'Blocked because Traffic-police verification required.', state: 'blocked', at: new Date().toISOString() }],
  },
]

async function waitForServer() {
  for (let attempt = 0; attempt < 80; attempt += 1) {
    if (server.exitCode !== null) throw new Error(`Vite exited during startup.\n${serverOutput}`)
    try {
      const response = await fetch(origin)
      if (response.ok) return
    } catch {}
    await delay(150)
  }
  throw new Error(`Vite did not start.\n${serverOutput}`)
}

try {
  await waitForServer()
  browser = await chromium.launch({
    headless: true,
    executablePath: process.env.CHROME_BIN || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  })
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 } })
  page.on('pageerror', error => pageErrors.push(error.message))
  page.on('request', request => {
    const requestOrigin = new URL(request.url()).origin
    if (requestOrigin !== origin && requestOrigin !== apiOrigin) externalRequests.push(request.url())
  })
  await page.route(`${apiOrigin}/api/**`, async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (request.method() === 'GET' && path === '/api/health') {
      await route.fulfill({ json: { mode: 'hosted_demo', hosted: true, services: { firebase: false, firebase_auth_login: false, maps: false, routes: false, gemini: false, local_ollama: false, vercel_ai_gateway: false }, status: {} } })
      return
    }
    if (request.method() === 'GET' && path === '/api/incidents') {
      await route.fulfill({ json: { incidents } })
      return
    }
    const approvalMatch = path.match(/^\/api\/incidents\/([^/]+)\/approve-alerts$/)
    if (request.method() === 'POST' && approvalMatch) {
      approvalCalls += 1
      const incident = incidents.find(item => item.id === approvalMatch[1])
      if (!incident || incident.source !== 'synthetic_demo') {
        await route.fulfill({ status: 409, json: { detail: 'Synthetic smoke only' } })
        return
      }
      incident.alert_state = 'approved_simulated'
      await route.fulfill({ json: { incident, published: false, channels: 'simulation_only' } })
      return
    }
    await route.fulfill({ status: 404, json: { detail: 'No network action is configured in this UI smoke.' } })
  })

  await page.goto(origin, { waitUntil: 'domcontentloaded' })
  const failedReview = page.getByRole('button', { name: 'Review blocked' })
  await failedReview.waitFor({ state: 'visible' })
  if (!(await failedReview.isDisabled())) throw new Error('Approval remained enabled after the specialist request failed')
  if (!(await page.getByText(/Public incidents need traffic-police verification and a passing specialist\/safety review before approval/).isVisible())) throw new Error('Failed-review explanation is missing')

  await page.getByRole('button', { name: 'Help & guidance' }).click()
  await page.waitForFunction(() => {
    const rect = document.querySelector('#help-guidance')?.getBoundingClientRect()
    return !!rect && rect.top < innerHeight && rect.bottom > 0
  })
  for (const text of ['Start with the built-in demo', 'If an agent or review fails', 'Routes require verified inputs', 'Hosted demo privacy']) {
    if (!(await page.getByText(text, { exact: true }).isVisible())) throw new Error(`Help guidance is missing: ${text}`)
  }
  await page.getByRole('button', { name: /Back to overview/ }).click()

  await page.setViewportSize({ width: 390, height: 844 })
  const menuButton = page.getByRole('button', { name: 'Open navigation menu' })
  await menuButton.click()
  if (await menuButton.getAttribute('aria-expanded') !== 'true') throw new Error('Mobile navigation did not open')
  await page.locator('#operator-navigation').getByRole('button', { name: 'Help & guidance' }).click()
  await page.waitForFunction(() => {
    const rect = document.querySelector('#help-guidance')?.getBoundingClientRect()
    return !!rect && rect.top < innerHeight && rect.bottom > 0
  })
  if (await page.locator('#operator-navigation').evaluate(node => node.classList.contains('sidebar-open'))) throw new Error('Help navigation did not close the mobile drawer')
  const mobileWidth = await page.evaluate(() => ({ viewport: innerWidth, document: document.documentElement.scrollWidth }))
  if (mobileWidth.document > mobileWidth.viewport) throw new Error(`Help section overflows at 390px: ${JSON.stringify(mobileWidth)}`)

  await page.locator('#incident-map').scrollIntoViewIfNeeded()
  await page.locator('button.incident-row').filter({ hasText: 'Passing Synthetic Demo' }).click()
  const passingApproval = page.getByRole('button', { name: 'Review & approve' })
  await passingApproval.waitFor({ state: 'visible' })
  if (await passingApproval.isDisabled()) throw new Error('Approval was disabled for a passing synthetic demo')
  const approvalResponse = page.waitForResponse(response => response.url().includes('/passing-synthetic-demo/approve-alerts'))
  await passingApproval.click()
  const approval = await (await approvalResponse).json()
  if (approval.published !== false || approval.channels !== 'simulation_only' || approvalCalls !== 1) throw new Error('Passing synthetic approval did not remain simulation-only')
  await page.getByRole('button', { name: 'Approved' }).waitFor({ state: 'visible' })

  if (pageErrors.length) throw new Error(`Browser errors: ${JSON.stringify(pageErrors)}`)
  if (externalRequests.length) throw new Error(`Unexpected external requests: ${JSON.stringify(externalRequests)}`)
  console.log(JSON.stringify({
    result: 'PASS',
    checks: ['failed specialist disables approval with explanation', 'help guidance opens on desktop and mobile', 'mobile drawer closes after navigation', 'passing synthetic approval remains available and never publishes'],
    mobileWidth, approvalPublished: approval.published, approvalCalls, pageErrors, externalRequests,
  }, null, 2))
} finally {
  if (browser) await browser.close()
  if (server.exitCode === null) {
    server.kill('SIGTERM')
    await Promise.race([new Promise(resolve => server.once('exit', resolve)), delay(2000)])
  }
}
