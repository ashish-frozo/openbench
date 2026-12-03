import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import { applyProcedure, captureProcedure, signals } from '../../web/src/procedures'
import type { Workflow } from '../../web/src/model'

test('procedure ports support composition, unique IDs, units, and conditional checks', () => {
  const workflow: Workflow = {schema_version: '1.0', id: 'trials', name: 'Trials',
    resources: {meter: {adapter: 'simulated-meter', fixture: 'voltage-normal-v1'}}, steps: [
      {id: 'sensor', type: 'measure', resource: 'meter', args: {quantity: 'voltage_dc', count: 1, interval_ms: 0}},
      {id: 'average', type: 'aggregate', args: {operation: 'mean', input: {ref: 'sensor.samples'}}},
      {id: 'gate', type: 'assert_range', args: {input: {ref: 'average.value'}, lower: {unit: 'V', value: 0}, upper: {unit: 'V', value: 5}, inclusive: true}},
      {id: 'alert', type: 'annotate', when: {check: 'gate', status: 'FAIL'}, args: {source: {ref: 'average.value'}, label: 'outlier'}},
    ]}
  const meter = workflow.steps[0]
  if (meter.type !== 'measure') throw new Error('Expected the meter fixture')
  const serialized = JSON.parse(JSON.stringify({...meter, when: null, args: {...meter.args, until: null}}))
  expect([...signals([serialized]).keys()]).toEqual(['sensor.samples'])
  const bounded = {...meter, args: {...meter.args, until: {lower: 3.2, upper: 3.4}}}
  const waiting: Workflow = {...workflow, steps: [bounded, {...workflow.steps[1], when: {check: 'sensor', status: 'PASS'}}]}
  expect(captureProcedure(waiting, 0, 1, 'Wait then average').outputs.map(p => p.ref))
    .toEqual(['sensor.samples', 'sensor.status', 'average.value'])
  const gated = captureProcedure(waiting, 1, 1, 'Average when ready')
  const bound = applyProcedure(waiting, gated, 2, {'sensor.samples': 'sensor.samples', 'sensor.status': 'sensor.status'})
  expect(bound.workflow.steps.at(-1)?.when?.check).toBe('sensor')
  const unit = captureProcedure(workflow, 1, 2, 'Judge')
  unit.inputs[0].name = 'source'
  unit.outputs[0].name = 'result'
  expect(() => applyProcedure(workflow, unit, 0, {source: 'sensor.samples'})).toThrow('compatible')
  const result = applyProcedure(workflow, unit, 4, {source: 'sensor.samples'})
  expect(result.outputs[0]).toEqual({name: 'result', ref: 'average-2.value'})
  const alert = captureProcedure(workflow, 3, 3, 'Tag failure')
  const annotated = applyProcedure(result.workflow, alert, 6, {'gate.status': 'gate-2.status', 'average.value': 'average-2.value'})
  expect(annotated.workflow.steps.at(-1)).toMatchObject({when: {check: 'gate-2'}, args: {source: {ref: 'average-2.value'}}})
  const composite = captureProcedure(annotated.workflow, 4, 6, 'Judge and tag')
  expect(composite.inputs.map(p => p.ref)).toEqual(['sensor.samples'])
  expect(applyProcedure(workflow, composite, 4, {'sensor.samples': 'sensor.samples'}).workflow.steps).toHaveLength(7)
  const other = structuredClone(workflow)
  other.steps[0] = {id: 'sensor', type: 'import_csv', args: {file: 'x.csv', column: 'T', unit: 'degC'}}
  expect(() => applyProcedure(other, unit, 4, {source: 'sensor.samples'})).toThrow('compatible')
})

test('exports named procedures and binds an imported library in another browser project', async ({page, browser, baseURL}) => {
  await page.goto('/')
  await page.getByRole('button', {name: 'Start with example'}).click()
  await page.getByRole('button', {name: 'Edit workflow', exact: true}).click()
  await page.getByText('Procedure library', {exact: true}).click()
  await page.getByText('Create from workflow', {exact: true}).click()
  await page.getByLabel('From step').fill('2')
  await page.getByLabel('Through step').fill('3')
  await page.getByRole('button', {name: 'Review ports'}).click()
  await page.getByLabel('Procedure name').fill('Voltage check')
  await page.getByLabel('Input name for readings.samples').fill('Source samples')
  await page.getByLabel('Output name for mean.value').fill('Average volts')
  await page.getByRole('button', {name: 'Save procedure'}).click()
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', {name: 'Export procedure library'}).click()])
  const payload = await readFile((await download.path())!)
  const library = JSON.parse(payload.toString())
  expect(library.procedures[0].steps).toHaveLength(2)
  const destination = await browser.newContext({baseURL})
  try {
    const next = await destination.newPage()
    await next.goto('/')
    await next.getByRole('button', {name: 'Start with example'}).click()
    await next.getByRole('button', {name: 'Edit workflow', exact: true}).click()
    await next.getByText('Procedure library', {exact: true}).click()
    const upload = next.getByLabel('Import procedure library')
    await upload.setInputFiles({name: 'library.json', mimeType: 'application/json', buffer: payload})
    await expect(next.getByRole('combobox', {name: 'Bind Source samples (V)'})).toHaveValue('readings.samples')
    await next.getByRole('button', {name: 'Insert procedure'}).click()
    await expect(next.getByText(/Procedure inserted.*Average volts → mean-2.value/)).toBeVisible()
    await next.getByRole('button', {name: 'Run Simulation'}).click()
    await expect(next.getByRole('region', {name: 'Run console'}).locator('.console-header').getByText('PASS', {exact: true})).toBeVisible()
    library.version = 2
    await upload.setInputFiles({name: 'unsupported.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(library))})
    await expect(next.locator('.procedure-library [role=status]')).toContainText(/version|Input should be 1/)
    await expect(next.getByRole('combobox', {name: 'Saved procedure'})).toHaveValue('Voltage check')
  } finally { await destination.close() }
})
