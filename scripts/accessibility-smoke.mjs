import { chromium } from 'playwright'

const base = 'http://127.0.0.1:18732'
const browser = await chromium.launch({ headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' })
const pageErrors = []
const externalRequests = []
const results = []

async function tabUntil(page, target, maxTabs = 60) {
  if (await target.count() !== 1) throw new Error(`Keyboard target must resolve to one element, got ${await target.count()}`)
  for (let i = 0; i < maxTabs; i++) {
    await page.keyboard.press('Tab')
    if (await target.evaluate(element => element === document.activeElement).catch(() => false)) return
    const active = await page.evaluate(() => {
      const element = document.activeElement
      if (!(element instanceof HTMLElement) || element === document.body) return null
      const box = element.getBoundingClientRect()
      return { text: element.getAttribute('aria-label') || element.innerText, x: box.x, y: box.y, width: box.width, height: box.height }
    })
    if (active && (active.x + active.width < 0 || active.x > page.viewportSize().width || active.y + active.height < 0 || active.y > page.viewportSize().height)) {
      throw new Error(`Keyboard focus moved off-screen: ${JSON.stringify(active)}`)
    }
  }
  throw new Error('Could not reach target by pressing Tab')
}

async function assertVisibleFocus(page, selector, label) {
  const locator = typeof selector === 'string' ? page.locator(selector) : selector
  const style = await locator.evaluate(element => {
    const css = getComputedStyle(element)
    const authoredRing = Array.from(document.styleSheets).some(sheet => Array.from(sheet.cssRules).some(rule => rule.cssText.includes('button:focus-visible') && rule.cssText.includes('125, 231, 191')))
    return { outlineStyle: css.outlineStyle, outlineWidth: parseFloat(css.outlineWidth), outlineColor: css.outlineColor, focusVisible: element.matches(':focus-visible'), authoredRing }
  })
  if (!style.focusVisible || style.outlineStyle === 'none' || style.outlineWidth < 2 || !style.authoredRing) throw new Error(`${label} has no authored visible keyboard focus ring: ${JSON.stringify(style)}`)
  return style
}

async function assertFocusContainer(page, selector, label) {
  const style = await page.locator(selector).evaluate(element => {
    const css = getComputedStyle(element)
    return { outlineStyle: css.outlineStyle, outlineWidth: parseFloat(css.outlineWidth), outlineColor: css.outlineColor }
  })
  if (style.outlineStyle === 'none' || style.outlineWidth < 2 || style.outlineColor !== 'rgb(125, 231, 191)') {
    throw new Error(`${label} has no teal focus boundary: ${JSON.stringify(style)}`)
  }
  return style
}

async function contrast(page, selector) {
  return page.locator(selector).evaluate(element => {
    const rgb = value => (value.match(/[\d.]+/g) || []).slice(0, 3).map(Number)
    const luminance = value => {
      const [r, g, b] = rgb(value).map(component => {
        const channel = component / 255
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
      })
      return 0.2126 * r + 0.7152 * g + 0.0722 * b
    }
    const foreground = getComputedStyle(element).color
    let node = element
    let background = 'rgb(7, 21, 29)'
    while (node && node !== document.documentElement) {
      const candidate = getComputedStyle(node).backgroundColor
      if (candidate !== 'rgba(0, 0, 0, 0)' && !candidate.endsWith(', 0)')) { background = candidate; break }
      node = node.parentElement
    }
    const a = luminance(foreground), b = luminance(background)
    return { text: element.innerText?.trim().replace(/\s+/g, ' '), foreground, background,
      ratio: Number(((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)).toFixed(2)) }
  })
}

async function runFlow(width) {
  const page = await browser.newPage({ viewport: { width, height: width === 390 ? 844 : 960 } })
  page.setDefaultTimeout(7000)
  console.log(`Starting ${width}px`)
  page.on('pageerror', error => pageErrors.push(error.message))
  page.on('request', request => { if (new URL(request.url()).origin !== base) externalRequests.push(request.url()) })
  await page.goto(base, { waitUntil: 'domcontentloaded', timeout: 10000 })
  await page.getByRole('heading', { name: 'Incident command' }).waitFor({ timeout: 10000 })
  console.log(`Loaded ${width}px`)

  if (width === 390) {
    const menu = page.getByRole('button', { name: 'Open navigation menu' })
    await page.keyboard.press('Tab')
    if (!(await menu.evaluate(element => element === document.activeElement))) throw new Error('Hidden mobile sidebar intercepted the first Tab')
    const firstFocus = await assertVisibleFocus(page, '.menu-toggle', 'Mobile menu button')
    const menuBox = await menu.boundingBox()
    if (!menuBox || menuBox.x < 0 || menuBox.x + menuBox.width > width) throw new Error('Mobile menu focus target is not on-screen')
    await page.keyboard.press('Enter')
    await page.waitForFunction(() => document.activeElement?.matches('#operator-navigation .nav-item'), null, { timeout: 5000 })
    console.log('Menu focus moved to first nav item')
    if (await page.getByRole('button', { name: 'Open navigation menu' }).getAttribute('aria-expanded') !== 'true') throw new Error('Mobile menu did not expose expanded state')
    await page.keyboard.press('Shift+Tab')
    if (!(await page.getByRole('button', { name: 'Close navigation menu' }).evaluate(element => element === document.activeElement))) throw new Error('Open menu has no keyboard-reachable close control')
    const closeFocus = await assertVisibleFocus(page, '.mobile-close', 'Mobile close button')
    await page.keyboard.press('Escape')
    console.log('Escape pressed')
    await page.waitForFunction(() => {
      const trigger = document.querySelector('.menu-toggle')
      return trigger?.getAttribute('aria-expanded') === 'false' && trigger === document.activeElement
    }, null, { timeout: 2000 })
    if (await menu.getAttribute('aria-expanded') !== 'false') throw new Error('Closed menu aria-expanded state is incorrect')
    results.push({ width, mobileMenuKeyboard: 'pass', focus: { open: firstFocus, close: closeFocus } })
  }

  for (let run = 0; run < 2; run++) {
    const demo = page.getByRole('button', { name: /Run (demo flow|scripted simulation)/ })
    await tabUntil(page, demo)
    const focus = await assertVisibleFocus(page, '.btn-primary', `Run demo at ${width}px`)
    const focusBoundary = await assertFocusContainer(page, '.heading-actions', `Primary action at ${width}px`)
    console.log(`Starting demo ${run+1} ${width}px`)
    const response = page.waitForResponse(item => /\/api\/demo\/(run|simulate)$/.test(new URL(item.url()).pathname) && item.request().method() === 'POST')
    await page.keyboard.press('Enter')
    await response
    console.log(`Demo response received ${run+1} ${width}px`)
    await page.getByText('Two-vehicle collision', { exact: true }).first().waitFor()
    results.push({ width, flow: `synthetic demo ${run + 1}`, focus, focusBoundary })
  }

  console.log(`Demos complete ${width}px`)
  const incidentRows = page.locator('button.incident-row').filter({ hasText: 'AWAITING REVIEW' })
  if (await incidentRows.count() < 2) throw new Error('Could not create two pending synthetic incidents for keyboard selection')
  const row = incidentRows.nth(0)
  await tabUntil(page, row)
  console.log(`Incident focus reached ${width}px`)
  const incidentFocus = await assertVisibleFocus(page, row, `Incident selection at ${width}px`)
  await page.keyboard.press('Enter')
  if (!(await row.evaluate(element => element.classList.contains('selected')))) throw new Error('Enter did not select the focused incident')

  const approval = page.getByRole('button', { name: 'Review & approve' })
  await tabUntil(page, approval)
  const approvalFocus = await assertVisibleFocus(page, '.btn-approve', `Review control at ${width}px`)
  const approvalBoundary = await assertFocusContainer(page, '.approval-row', `Review control at ${width}px`)
  const approvalResponse = page.waitForResponse(item => item.url().includes('/approve-alerts') && item.request().method() === 'POST')
  await page.keyboard.press('Enter')
  const approvalResult = await (await approvalResponse).json()
  if (approvalResult.published !== false || approvalResult.channels !== 'simulation_only') throw new Error('Keyboard review action escaped simulation-only mode')

  const checks = []
  for (const selector of ['.nav-label', '.page-heading p', '.authority-console small', '.pin-confirm', '.btn-approve', '.resolve-inline']) {
    const value = await contrast(page, selector)
    if (value.ratio < 4.5) throw new Error(`Contrast below 4.5:1 at ${width}px for ${selector}: ${JSON.stringify(value)}`)
    checks.push({ selector, ratio: value.ratio })
  }

  console.log(`Review submitted ${width}px`)
  const resolve = page.locator('.workflow-footer .resolve-inline')
  await tabUntil(page, resolve)
  const resolveFocus = await assertVisibleFocus(page, '.resolve-inline', `Resolve control at ${width}px`)
  const resolveResponse = page.waitForResponse(item => item.url().endsWith('/resolve') && item.request().method() === 'POST')
  await page.keyboard.press('Enter')
  const resolution = await (await resolveResponse).json()
  if (!resolution.resolved) throw new Error('Keyboard resolve action was not recorded')

  const verification = page.getByRole('button', { name: 'Verify incident' })
  const pin = page.getByRole('checkbox', { name: 'Confirm reported map pin' })
  if (!(await verification.isDisabled()) || !(await pin.isDisabled())) throw new Error('Verification should remain disabled without Firebase credentials')
  if (!(await page.getByLabel('Operator email').isDisabled()) || !(await page.getByLabel('Operator password').isDisabled()) || !(await page.getByRole('button', { name: 'Sign in' }).isDisabled())) throw new Error('Operator sign-in must remain disabled without Firebase configuration')

  const dimensions = await page.evaluate(() => ({ viewport: innerWidth, document: document.documentElement.scrollWidth }))
  if (dimensions.document > dimensions.viewport) throw new Error(`Horizontal overflow at ${width}px: ${JSON.stringify(dimensions)}`)
  results.push({ width, incidentSelection: incidentFocus, approval: approvalFocus, approvalBoundary, resolution: resolveFocus,
    verification: 'operator sign-in, pin confirmation and police actions disabled in this no-credential run',
    contrast: checks, dimensions })
  await page.close()
}

try {
  await runFlow(1440)
  await runFlow(390)
  if (pageErrors.length) throw new Error(`Browser errors: ${JSON.stringify(pageErrors)}`)
  if (externalRequests.length) throw new Error(`Unexpected external requests: ${JSON.stringify(externalRequests)}`)
  console.log(JSON.stringify({ result: 'PASS', serviceMode: 'local hosted-mode mocks only', externalCalls: 0, pageErrors, results }, null, 2))
} finally {
  await browser.close()
}
