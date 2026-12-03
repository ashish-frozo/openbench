import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

async function preview(page: Page, name: string, values: string) {
  await page.getByLabel('Choose CSV file').setInputFiles({name, mimeType: 'text/csv', buffer: Buffer.from(values)})
  await page.getByRole('button', {name: 'Import and preview CSV'}).click()
  await expect(page.getByLabel('Numeric CSV column')).toBeVisible()
}

test('checks a customer CSV from welcome and keeps the previous result tied to its source', async ({page}) => {
  await page.goto('/')
  await page.getByRole('button', {name: 'Use my CSV'}).click()
  await preview(page, 'chamber.csv', 'sensor,chamber_c\na,20\nb,22\nc,24\n')
  await expect(page.getByLabel('Numeric CSV column')).toHaveValue('chamber_c')
  await page.getByLabel('Measurement unit').selectOption('degC')
  await page.getByLabel('Lower limit', {exact: true}).fill('18')
  await page.getByLabel('Upper limit', {exact: true}).fill('26')
  await page.getByRole('button', {name: 'Create measurement'}).click()
  await page.getByRole('button', {name: 'Run CSV replay'}).click()
  const result = page.getByRole('region', {name: 'Run console'})
  await expect(result.getByText('PASS', {exact: true}).first()).toBeVisible()
  await expect(result.getByText('CSV replay · chamber.csv · chamber_c · 3 readings')).toBeVisible()
  await expect(result.locator('.reading-value')).toHaveText('22 degC')
  await page.getByRole('button', {name: 'Change CSV'}).click()
  await preview(page, 'hot.csv', 'hot_c\n35\n39\n')
  await page.getByRole('button', {name: 'Use CSV column'}).click()
  await expect(result.getByText('CSV replay · chamber.csv · chamber_c · 3 readings')).toBeVisible()
  await expect(page.getByLabel('Measurement settings').getByText('hot.csv')).toBeVisible()
  await page.getByRole('button', {name: 'Run CSV replay'}).click()
  await expect(result.getByText('FAIL', {exact: true}).first()).toBeVisible()
  await expect(result.getByText('CSV replay · hot.csv · hot_c · 2 readings')).toBeVisible()
  await page.reload()
  await expect(result.getByText('CSV replay · hot.csv · hot_c · 2 readings')).toBeVisible()
})
