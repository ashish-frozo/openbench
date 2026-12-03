import { expect, test } from '@playwright/test'

test('debugger pauses between real blocks, resumes after reload and inspects the wired value', async ({page}) => {
  await page.goto('/')
  await page.getByRole('button', {name: 'Start with example'}).click()
  await page.getByRole('button', {name: 'Edit workflow'}).click()
  await page.getByRole('button', {name: 'Debug blocks'}).click()
  const panel = page.getByRole('region', {name: 'Block debugger'})
  await expect(panel).toContainText('Paused before Measure')
  await panel.getByRole('button', {name: 'Run next block'}).click()
  await expect(panel).toContainText('Input from readings.samples')
  await page.reload()
  await expect(panel).toContainText('Input from readings.samples')
  await panel.getByRole('button', {name: 'Run next block'}).click()
  await expect(panel).toContainText('Input from mean.value · 3.3 V')
  await page.getByRole('button', {name: 'Stop', exact: true}).click()
  await expect(page.getByText('Partial results · Run stopped by operator')).toBeVisible()
})
