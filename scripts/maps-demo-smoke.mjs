import { chromium } from 'playwright'

const ui = 'http://127.0.0.1:15175'
const api = 'http://127.0.0.1:18732'
const browser = await chromium.launch({ headless: true, executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' })
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
const errors = []
let mapsRequest = null
page.on('pageerror', error => errors.push(error.message))
await page.route('**/*', async route => {
  const url = new URL(route.request().url())
  if (url.origin === 'https://maps.googleapis.com') {
    mapsRequest = { key: url.searchParams.get('key'), path: url.pathname, callback: url.searchParams.get('callback') }
    await route.fulfill({ contentType: 'application/javascript', body: `
      window.google = { maps: {
        Map: class { constructor(node, options) { this.node=node; this.center=options.center; node.innerHTML='<div class="mock-google-map" data-center="'+options.center.lat+','+options.center.lng+'">Google Maps mock base layer</div>'; } setCenter(center) { this.center=center; this.node.firstChild.dataset.center=center.lat+','+center.lng; } },
        Marker: class { constructor(options) { window.__roadguardMockMarker=options; } setMap(map) { this.map=map; } }
      }};
      const callback = new URL(document.currentScript.src).searchParams.get('callback');
      if (callback) window[callback]();
    ` })
    return
  }
  if (![ui, api].includes(url.origin)) {
    await route.abort()
    return
  }
  await route.continue()
})

try {
  await page.goto(ui, { waitUntil: 'networkidle' })
  await page.getByRole('button', { name: /Run demo flow/ }).click()
  const map = page.locator('.mock-google-map')
  await map.waitFor({ state: 'visible', timeout: 10000 })
  await page.getByText('Google Maps base map loaded · no live traffic data').waitFor({ state: 'visible' })
  if (!mapsRequest || mapsRequest.key !== 'demo-smoke-key' || mapsRequest.path !== '/maps/api/js' || mapsRequest.callback !== '__roadguardGoogleMapsReady') throw new Error('Expected the public Maps Demo Key to load the mocked Maps JavaScript API through its readiness callback')
  const center = await map.getAttribute('data-center')
  if (!center || !(await windowMarker(page))) throw new Error('Expected a reported-incident marker at the selected synthetic coordinates')
  if (errors.length) throw new Error(`Browser errors: ${errors.join('; ')}`)
  console.log(JSON.stringify({ result: 'PASS', mode: 'mocked Maps JavaScript only', mapLayer: await map.innerText(), center, marker: 'synthetic report only', traffic: 'not live', noGoogleNetworkRequest: true, pageErrors: errors }, null, 2))
} finally {
  await browser.close()
}

async function windowMarker(page) {
  return page.evaluate(() => Boolean((window).__roadguardMockMarker))
}
