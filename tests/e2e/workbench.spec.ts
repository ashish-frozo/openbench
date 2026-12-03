import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { mkdir, readFile } from 'node:fs/promises'

const evidence = 'docs/evidence'
const capture = process.env.OPENBENCH_CAPTURE === '1'

async function starter(page: Page, edit = false) {
  await page.goto('/')
  await page.getByRole('button', {name: 'Start with example'}).click()
  await expect(page.locator('main h1')).toHaveText('Voltage stability')
  if (edit) await page.getByRole('button', {name: 'Edit workflow', exact: true}).click()
}

function verdict(page: Page, status: string) {
  return page.getByRole('region', {name: 'Run console'}).locator('.console-header').getByText(status, {exact: true})
}

test('onboarding, edits, verdicts, report, comparison, and offline draft', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 800})
  await page.emulateMedia({colorScheme: 'light', reducedMotion: 'reduce'})
  const outside: string[] = []
  await page.route('**/*', route => {
    const url = route.request().url()
    if (!url.startsWith('http://127.0.0.1:8787/')) {
      outside.push(url)
      return route.abort()
    }
    return route.continue()
  })
  await page.goto('/')
  await expect(page.getByRole('heading', {name: 'Start a measurement'})).toBeVisible()
  await expect(page.getByRole('button', {name: 'Start with example'})).toBeEnabled()
  if (capture) {
    await mkdir(evidence, {recursive: true})
    await page.screenshot({path: evidence + '/welcome.png', fullPage: true})
  }
  await page.getByRole('button', {name: 'Start with example'}).click()
  await expect(page.getByRole('heading', {name: 'Measurement setup'})).toBeVisible()
  await expect(page.getByRole('heading', {name: 'Step palette'})).toHaveCount(0)
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(verdict(page, 'PASS')).toBeVisible()
  await expect(page.getByRole('img', {name: /5 readings/})).toBeVisible()
  const console = page.getByRole('region', {name: 'Run console'})
  const [download] = await Promise.all([page.waitForEvent('download'), console.getByRole('link', {name: /HTML/}).click()])
  expect(download.suggestedFilename()).toBe('report.html')
  const report = await readFile((await download.path())!, 'utf8')
  const artifactPage = await page.context().newPage()
  await artifactPage.setContent(report)
  await expect(artifactPage.getByRole('heading', {name: 'PASS', exact: true})).toBeVisible()
  await artifactPage.close()
  expect(await console.ariaSnapshot()).toContain('PASS')
  expect((await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()).violations).toEqual([])
  if (capture) await page.screenshot({path: evidence + '/workbench-1280x800.png', fullPage: true})
  await expect(page.getByText('Limits used in this run')).toBeVisible()
  await page.getByLabel('Lower limit (V)', {exact: true}).fill('3.35')
  await expect(page.getByText('Run again to test these limits.')).toBeVisible()
  await expect(verdict(page, 'PASS')).toBeVisible()
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(verdict(page, 'FAIL')).toBeVisible()
  await expect(page.getByText('Outside limits', {exact: true})).toBeVisible()
  await page.getByRole('button', {name: 'History', exact: true}).click()
  await page.getByRole('button', {name: 'Compare last two runs'}).click()
  await expect(page.getByRole('heading', {name: 'Comparable runs'})).toBeVisible()
  if (capture) await page.screenshot({path: evidence + '/comparison.png', fullPage: true})
  await page.getByRole('button', {name: 'Edit workflow', exact: true}).click()
  await page.getByRole('button', {name: 'Copilot', exact: true}).click()
  await page.getByRole('button', {name: 'Explain selected run'}).click()
  await expect(page.getByText(/observed 3\.3 V.*3\.35 to 3\.4 V/)).toBeVisible()
  await page.getByRole('button', {name: 'Use voltage example'}).click()
  await page.getByRole('button', {name: 'Preview draft'}).click()
  await expect(page.getByRole('heading', {name: 'Review draft'})).toBeVisible()
  await page.getByRole('button', {name: 'Discard', exact: true}).click()
  await expect(page.getByRole('heading', {name: 'Review draft'})).toHaveCount(0)
  await page.getByRole('button', {name: 'Preview draft'}).click()
  await page.getByRole('button', {name: 'Apply draft', exact: true}).click()
  await expect(page.getByText('Draft applied. Review the editor before running.')).toBeVisible()
  await expect(verdict(page, 'FAIL')).toBeVisible()
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(verdict(page, 'PASS')).toBeVisible()
  expect(outside).toEqual([])
})

test('keyboard reorder blocks invalid run and restores the sequence', async ({page}) => {
  await starter(page, true)
  const move = page.getByRole('button', {name: 'Move readings down'})
  await move.focus()
  await expect(move).toBeFocused()
  await page.keyboard.press('Enter')
  await page.getByRole('button', {name: 'Validate', exact: true}).click()
  await expect(page.getByRole('alert')).toContainText('earlier enabled step')
  await expect(page.getByRole('button', {name: 'Run Simulation'})).toBeDisabled()
  await page.getByRole('button', {name: 'Undo', exact: true}).click()
  await page.getByRole('button', {name: 'Flow', exact: true}).click()
  await expect(page.getByLabel('Input for mean')).toHaveValue('readings.samples')
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(verdict(page, 'PASS')).toBeVisible()
})

test('reload resumes event replay and stop retains samples', async ({page}) => {
  await page.setViewportSize({width: 1024, height: 768})
  await page.emulateMedia({colorScheme: 'light'})
  await starter(page, true)
  await page.getByLabel('Interval (ms)').fill('850')
  await page.getByText('Advanced', {exact: true}).click()
  await page.getByLabel('Timeout (ms)').fill('9000')
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(page.getByRole('img', {name: /readings/})).toBeVisible()
  await page.reload()
  await expect(page.getByRole('button', {name: 'Stop', exact: true})).toBeVisible()
  await expect(page.getByRole('img', {name: /readings/})).toBeVisible()
  await page.getByRole('button', {name: 'Stop', exact: true}).click()
  await expect(verdict(page, 'CANCELED')).toBeVisible()
  await expect(page.getByText('Partial results · Run stopped by operator')).toBeVisible()
  await expect(page.getByRole('img', {name: /[1-4] readings/})).toBeVisible()
  const ids = await page.evaluate(async () => {
    const id = localStorage.getItem('openbench-project')
    const rid = localStorage.getItem(`openbench-run-${id}`)
    const run = await fetch(`/api/runs/${rid}`).then(response => response.json())
    return (run.events as {seq: number}[]).map(event => event.seq)
  })
  expect(ids).toEqual([...new Set(ids)])
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1024)
  if (capture) await page.screenshot({path: evidence + '/workbench-1024x768.png', fullPage: true})
})

test('tablet can run and review data with no horizontal overflow', async ({page}) => {
  await page.setViewportSize({width: 768, height: 1024})
  await page.emulateMedia({colorScheme: 'dark'})
  await starter(page)
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(verdict(page, 'PASS')).toBeVisible()
  await page.getByText('Other exports', {exact: true}).click()
  await expect(page.getByRole('link', {name: /JUnit/})).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(768)
  if (capture) await page.screenshot({path: evidence + '/workbench-768x1024.png', fullPage: true})
})

test('loading, permission failure, and confirmed YAML import are actionable', async ({page}) => {
  await page.route('**/api/templates', async route => {
    await new Promise(resolve => setTimeout(resolve, 300))
    await route.continue()
  })
  await page.goto('/')
  await expect(page.getByText('Loading workspace…')).toBeVisible()
  await expect(page.getByRole('button', {name: 'Import project'})).toBeEnabled()
  await page.locator('input[type=file]').setInputFiles({
    name: 'invalid.yaml', mimeType: 'application/yaml', buffer: Buffer.from('schema_version: ['),
  })
  await expect(page.getByText('invalid.yaml')).toBeVisible()
  await page.getByRole('button', {name: 'Confirm import'}).click()
  await expect(page.getByRole('alert')).toContainText('Invalid YAML')
  await page.locator('input[type=file]').setInputFiles({
    name: 'sample.yaml', mimeType: 'application/yaml',
    buffer: Buffer.from("schema_version: '1.0'\nid: sample\nname: Imported sample\nsteps: []"),
  })
  await page.getByRole('button', {name: 'Confirm import'}).click()
  await expect(page.getByRole('heading', {name: 'Imported sample'})).toBeVisible()
  await page.getByRole('button', {name: 'Add your first step', exact: true}).click()
  await expect(page.getByRole('heading', {name: 'Add your first block'})).toBeVisible()
  await page.getByRole('button', {name: 'Resources', exact: true}).click()
  await expect(page.getByText('No approved adapter available')).toBeVisible()
})

test('100-step editor renders and responds to keyboard edits', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 800})
  await page.goto('/')
  await expect(page.getByRole('button', {name: 'Start with example'})).toBeEnabled()
  await page.evaluate(async () => {
    const template = {
      schema_version: '1.0', id: 'hundred-steps', name: '100-step benchmark',
      steps: Array.from({length: 100}, (_, index) => ({
        id: `note-${index}`, type: 'note', args: {text: `Synthetic step ${index}`},
      })),
    }
    const response = await fetch('/api/projects', {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-OpenBench': 'workspace'},
      body: JSON.stringify({workflow: template}),
    })
    if (!response.ok) throw new Error(await response.text())
    localStorage.setItem('openbench-project', (await response.json()).id)
  })
  await page.reload()
  await expect(page.getByRole('heading', {name: '100-step benchmark'})).toBeVisible()
  await page.getByRole('button', {name: 'Edit workflow', exact: true}).click()
  await expect(page.locator('.step-card')).toHaveCount(100)
  const editorReady = await page.evaluate(() => performance.now())
  const responseTimes = await page.evaluate(async () => {
    const times: number[] = []
    for (let index = 0; index < 30; index++) {
      const select = document.querySelectorAll<HTMLButtonElement>('.step-select')[index % 2 ? 1 : 0]
      const start = performance.now()
      select.click()
      await new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))
      if (select.getAttribute('aria-pressed') !== 'true') throw new Error('The selection did not commit')
      times.push(performance.now() - start)
    }
    return times.sort((a, b) => a - b)
  })
  const p95 = responseTimes[Math.ceil(responseTimes.length * 0.95) - 1]
  expect(editorReady).toBeLessThan(3000)
  expect(p95).toBeLessThan(200)
  if (capture) {
    const {writeFile} = await import('node:fs/promises')
    await writeFile(evidence + '/browser-performance.json', JSON.stringify({
      viewport: '1280x800', editorReadyMs: Math.round(editorReady), editorSelectionP95Ms: Math.round(p95), iterations: 30,
      browser: await page.evaluate(() => navigator.userAgent),
    }, null, 2) + '\n')
  }
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(verdict(page, 'PASS')).toBeVisible()
})

test('imports a selected CSV, previews and binds the numeric column, and runs it', async ({page}) => {
  await page.goto('/')
  await page.getByRole('button', {name: 'Blank workflow', exact: true}).click()
  await page.getByRole('button', {name: 'Import CSV', exact: true}).click()
  await page.getByLabel('Choose CSV file').setInputFiles({
    name: 'readings.csv', mimeType: 'text/csv',
    buffer: Buffer.from('location,temperature\nroom,21.4\nhall,22.2\n'),
  })
  await page.getByRole('button', {name: 'Import and preview CSV'}).click()
  await expect(page.getByText('2 data rows · Preview of up to five rows')).toBeVisible()
  await expect(page.getByLabel('Numeric CSV column')).toHaveValue('temperature')
  await page.getByRole('button', {name: 'Use CSV column'}).click()
  await expect(page.getByLabel('Project CSV file')).toHaveValue(/^csv-[a-f0-9]{64}\.csv$/)
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(verdict(page, 'PASS')).toBeVisible()
  await expect(page.getByRole('img', {name: /2 readings, 21.4 to 22.2 degC/})).toBeVisible()
})

test('saves a reusable block and inserts it with independent IDs and bounds', async ({page}) => {
  await starter(page, true)
  await page.getByText('Reusable blocks', {exact: true}).click()
  await page.getByLabel('Block name').fill('Independent voltage check')
  await page.getByLabel('First step').fill('2')
  await page.getByLabel('Last step').fill('3')
  await page.getByRole('button', {name: 'Save block', exact: true}).click()
  await expect(page.getByText('Include the earlier step used by mean')).toBeVisible()
  await page.getByLabel('First step').fill('1')
  await page.getByRole('button', {name: 'Save block', exact: true}).click()
  await expect(page.getByText('Block saved in this browser.')).toBeVisible()
  await page.reload()
  await page.getByRole('button', {name: 'Edit workflow', exact: true}).click()
  await page.getByText('Reusable blocks', {exact: true}).click()
  await page.getByRole('button', {name: 'Insert Independent voltage check'}).click()
  await expect(page.locator('.step-card')).toHaveCount(8)
  await expect(page.getByRole('button', {name: 'Move readings-2 up'})).toBeVisible()
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(verdict(page, 'PASS')).toBeVisible()
  await expect(page.getByRole('button', {name: /^limits-2 /})).toBeVisible()
})


test('phone view runs and changes limits with full editor tools out of the way', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844})
  await starter(page)
  await page.getByRole('link', {name: 'Skip to workspace'}).focus()
  await expect(page.getByRole('link', {name: 'Skip to workspace'})).toBeInViewport()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('main')).toBeFocused()
  const run = page.getByRole('button', {name: 'Run Simulation', exact: true})
  await expect(run).toBeInViewport()
  await expect(page.getByRole('heading', {name: 'Step palette'})).toHaveCount(0)
  await run.click()
  await expect(verdict(page, 'PASS')).toBeVisible()
  await expect(page.getByRole('link', {name: 'Download report (HTML)'})).toBeVisible()
  await page.getByLabel('Lower limit (V)', {exact: true}).fill('3.38')
  await run.click()
  await expect(verdict(page, 'FAIL')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  if (capture) await page.screenshot({path: evidence + '/workbench-390x844.png', fullPage: true})
  await page.getByRole('button', {name: 'Edit workflow', exact: true}).click()
  await page.getByText('Workflow details', {exact: true}).click()
  await page.getByLabel('Workflow name').fill('Long measurement name '.repeat(6).trim())
  await page.getByRole('button', {name: 'Run', exact: true}).click()
  await expect(page.locator('main h1')).toContainText('Long measurement name')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('rewires an analysis input, runs the diagram, and inspects individual samples', async ({page}) => {
  await page.goto('/')
  await page.evaluate(async () => {
    const steps = ['first', 'second'].map(id => ({id, type: 'measure', resource: 'meter',
      args: {quantity: 'voltage_dc', count: 5, interval_ms: 10}}))
    const workflow = {schema_version: '1.0', id: 'wire-test', name: 'Two signals',
      resources: {meter: {adapter: 'simulated-meter', fixture: 'voltage-normal-v1'}},
      steps: [...steps, {id: 'mean', type: 'aggregate', args: {operation: 'mean', input: {ref: 'first.samples'}}}]}
    const response = await fetch('/api/projects', {method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-OpenBench': 'workspace'}, body: JSON.stringify({workflow})})
    if (!response.ok) throw new Error(await response.text())
    localStorage.setItem('openbench-project', (await response.json()).id)
  })
  await page.reload()
  await page.getByRole('button', {name: 'Open signal diagram'}).click()
  const input = page.getByLabel('Input for mean')
  await input.selectOption('second.samples')
  await page.getByRole('button', {name: 'Save', exact: true}).click()
  await page.reload()
  await page.getByRole('button', {name: 'Open signal diagram'}).click()
  await expect(input).toHaveValue('second.samples')
  await page.getByRole('button', {name: 'Run', exact: true}).click()
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(verdict(page, 'PASS')).toBeVisible()
  await page.getByLabel('Measurement step').selectOption('second')
  const cursor = page.getByRole('slider', {name: 'Inspect sample'})
  await cursor.focus()
  await cursor.press('Home')
  await expect(page.getByText(/Sample 1 of 5/)).toBeVisible()
  await page.getByRole('button', {name: 'Follow latest'}).click()
  await expect(page.getByText(/Sample 5 of 5/)).toBeVisible()
})

test('builds and runs a measurement with inline blocks on a phone', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844})
  await page.goto('/')
  await page.getByRole('button', {name: 'Blank workflow', exact: true}).click()
  await page.getByRole('button', {name: 'Measure with simulator'}).click()
  const meter = page.getByRole('group', {name: 'Settings for Measure', exact: true})
  await meter.getByLabel('Readings', {exact: true}).fill('3')
  await meter.getByRole('button', {name: 'Done'}).click()
  await expect(meter).toHaveCount(0)
  await page.getByRole('button', {name: 'Add block after measure-1'}).click()
  await page.locator('.insertion').getByRole('button', {name: 'Calculate statistic'}).click()
  const calculation = page.getByRole('group', {name: 'Settings for Calculate statistic'})
  await expect(calculation.getByRole('combobox', {name: 'Input', exact: true})).toHaveValue('measure-1.samples')
  await calculation.getByRole('combobox', {name: 'Statistic', exact: true}).selectOption('max')
  await page.getByRole('button', {name: 'Add block after aggregate-1'}).click()
  await page.locator('.insertion').getByRole('button', {name: 'Check limits'}).click()
  const check = page.getByRole('group', {name: 'Settings for Check limits'})
  await expect(check.getByRole('combobox', {name: 'Input', exact: true})).toHaveValue('aggregate-1.value')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await page.getByRole('button', {name: 'Run Simulation'}).click()
  await expect(verdict(page, 'PASS')).toBeVisible()
})
