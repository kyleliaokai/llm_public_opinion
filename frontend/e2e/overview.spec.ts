import { expect, test } from '@playwright/test'

test('overview renders with real and mock badges, no console errors', async ({ page }) => {
  const errors: string[] = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto('/overview')
  await expect(page.getByText('数据截至 2026-09-11')).toBeVisible()
  await expect(page.locator('.kpi-card')).toHaveCount(4)
  await expect(page.locator('.badge.mock').first()).toBeVisible()
  await expect(page.locator('.badge.real').first()).toBeVisible()
  await expect(page.locator('.opinion-item').first()).toBeVisible()
  await expect(page.locator('.world-map svg circle.dot').first()).toBeAttached()
  expect(errors).toEqual([])
})

test('selecting China switches to province map and syncs URL', async ({ page }) => {
  await page.goto('/overview')
  await page.locator('.country-rank-row', { hasText: '中国' }).click()
  await expect(page).toHaveURL(/country=CHN/)
  await expect(page.locator('.china-map')).toBeVisible()
  await page.getByText('← 返回全球').click()
  await expect(page).not.toHaveURL(/country=/)
  await expect(page.locator('.world-map')).toBeVisible()
})

test('shared URL restores filters', async ({ page }) => {
  await page.goto('/overview?pathogens=chikungunya&country=CHN&start=2025-07-01&end=2025-08-31')
  await expect(page.locator('.filter-bar')).toContainText('基孔肯雅热')
  await expect(page.locator('.filter-bar .sel-range input').first()).toHaveValue('2025-07-01')
  await expect(page.locator('.opinion-item').first()).toBeVisible()
})

test('stale shared link with unknown pathogen still renders', async ({ page }) => {
  await page.goto('/overview?pathogens=influenza,not_a_pathogen')
  await expect(page.locator('.kpi-card')).toHaveCount(4)
  await expect(page.locator('.state.err')).toHaveCount(0)
})

test('link whose only pathogen is unknown recovers instead of erroring', async ({ page }) => {
  await page.goto('/overview?pathogens=retired_pathogen')
  await expect(page.getByText('链接中的部分筛选项已不存在')).toBeVisible()
  await expect(page.locator('.kpi-card')).toHaveCount(4)
  await expect(page.locator('.state.err')).toHaveCount(0)
  await expect(page).not.toHaveURL(/retired_pathogen/)
})

test('end date past as_of shows the clamp note on cards', async ({ page }) => {
  await page.goto('/overview?start=2026-09-01&end=2026-12-31')
  await expect(page.locator('.card-note').first()).toContainText('数据截至日')
})
