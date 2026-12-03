import { spawn } from 'node:child_process'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as pause } from 'node:timers/promises'
import { chromium } from '@playwright/test'

const dir = await mkdtemp(join(tmpdir(), 'openbench-demo-'))
const base = 'http://127.0.0.1:18766'
const service = spawn('uv', ['run', '--no-sync', 'openbench', 'serve', '--workspace', join(dir, 'workspace'),
  '--port', '18766'], {stdio: 'inherit'})
const serviceExited = new Promise(resolve => service.once('exit', resolve))
let browser
try {
  for (let attempt = 0; ; attempt++) {
    if (service.exitCode !== null || attempt === 50) throw new Error('Demo service could not start')
    const ready = await fetch(base + '/api/health').then(response => response.ok, () => false)
    if (ready) break
    await pause(100)
  }
  browser = await chromium.launch()
  const size = {width: 1280, height: 800}
  const context = await browser.newContext({viewport: size, colorScheme: 'light', recordVideo: {dir, size}})
  const page = await context.newPage()
  const button = name => page.getByRole('button', {name, exact: true})
  const verdict = value => page.locator('.console-header').getByText(value, {exact: true}).waitFor()
  await page.goto(base)
  await button('Start with example').waitFor()
  await pause(3300)
  await button('Start with example').click()
  await pause(3000)
  await button('Run Simulation').click()
  await verdict('PASS')
  await pause(5000)
  await page.getByLabel('Lower limit (V)', {exact: true}).fill('3.35')
  await pause(3000)
  await button('Run Simulation').click()
  await verdict('FAIL')
  await pause(4000)
  await button('History').click()
  await button('Compare last two runs').click()
  await page.getByRole('heading', {name: 'Comparable runs'}).waitFor()
  await pause(5000)
  await button('Edit workflow').click()
  await button('Copilot').click()
  await button('Use voltage example').click()
  await button('Preview draft').click()
  await page.getByRole('heading', {name: 'Review draft'}).waitFor()
  await pause(5500)
  await button('Apply draft').click()
  await button('Run Simulation').click()
  await verdict('PASS')
  await pause(3000)
  const download = page.waitForEvent('download')
  await page.getByRole('region', {name: 'Run console'}).getByRole('link', {name: /HTML/}).click()
  await download
  await pause(3000)
  const video = page.video()
  await context.close()
  await video.saveAs(process.argv[2] ?? 'docs/evidence/demo.webm')
} finally {
  await browser?.close()
  service.kill('SIGTERM')
  await serviceExited
  await rm(dir, {recursive: true, force: true})
}
