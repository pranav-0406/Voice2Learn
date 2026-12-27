// Measures how smooth the pictures are and how much memory the browser uses, with and without a graphics chip.
// node tests/weight.mjs   (the server must be running)
import { createRequire } from 'node:module'
import { execFileSync } from 'node:child_process'
const { chromium } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const address = process.env.V2L_URL ?? 'http://localhost:8420'
const memory = folder => {
  // Private memory of the processes of this one browser, found by its own profile folder.
  const command = `Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object { $_.CommandLine -like '*${folder}*' } | ForEach-Object { $t = if ($_.CommandLine -match '--type=([a-z-]+)') { $Matches[1] } else { 'browser' }; "$t $([math]::Round((Get-Process -Id $_.ProcessId).PrivateMemorySize64/1MB))" }`
  return execFileSync('powershell', ['-NoProfile', '-Command', command]).toString().trim().split(/\r?\n/)
}
async function measure(name, args, size, calm = false) {
  const folder = `v2l-weight-${Date.now()}`
  const context = await chromium.launchPersistentContext(`${process.env.TEMP}/${folder}`, { channel: 'msedge', args, viewport: size, reducedMotion: calm ? 'reduce' : 'no-preference' })
  const page = await context.newPage()
  const client = await context.newCDPSession(page); await client.send('Performance.enable')
  const busy = async () => { const { metrics } = await client.send('Performance.getMetrics'); return metrics.find(metric => metric.name === 'TaskDuration').value }
  await page.goto(address)
  const run = (scene, level) => page.evaluate(async ([scene, level]) => {
    const canvas = document.createElement('canvas')
    canvas.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;z-index:9'
    document.querySelector('#test-matter')?.remove(); canvas.id = 'test-matter'
    document.body.append(canvas)
    const { createMatter } = await import('/matter.js')
    const matter = createMatter(canvas)
    matter.colours('#1b4db8', '#0c2b80'); matter.water(innerHeight - 100); matter.show(scene); matter.voice(level)
    await new Promise(done => setTimeout(done, 5000)) // it settles, and may lower its quality
    const draws = []; let last = performance.now()
    await new Promise(done => { const look = () => { const now = performance.now(); draws.push(now - last); last = now; draws.length < 240 && now < start + 4000 ? requestAnimationFrame(look) : done() }; const start = now0; look() })
    draws.sort((a, b) => a - b)
    return { fps: Math.round(1000 / (draws.reduce((a, b) => a + b) / draws.length)), slowest5: Math.round(draws[Math.floor(draws.length * .95)]), ...matter.info() }
  }, [scene, level]).catch(error => ({ error: error.message }))
  await page.evaluate(() => { globalThis.now0 = performance.now() + 5000 })
  const before = await busy()
  const result = await run('mixed', .6)
  const used = (await busy()) - before
  console.log(name, JSON.stringify({ ...result, mainThread: `${Math.round(used / 9 * 100)}%`, memoryMB: memory(folder).join(', ') }))
  await context.close()
}
await measure('graphics chip, 1440x860', [], { width: 1440, height: 860 })
await measure('graphics chip, 1920x1080', [], { width: 1920, height: 1080 })
await measure('no graphics chip (software drawing), 1366x768', ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--disable-gpu-rasterization'], { width: 1366, height: 768 })
await measure('no WebGL at all, 1366x768', ['--disable-gpu', '--disable-3d-apis'], { width: 1366, height: 768 })
await measure('still pictures, 1440x860', [], { width: 1440, height: 860 }, true)
