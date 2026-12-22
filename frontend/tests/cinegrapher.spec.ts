import { expect, test } from '@playwright/test'

test.beforeAll(async ({ request }) => {
  const response = await request.get('/api/v1/regions/')
  expect(response.ok()).toBeTruthy()
  expect((await response.json()).demo, 'Run with MOVIE_PROVIDER=demo and seed_demo').toBe(true)
})

test('the spotlight, catalogue tabs and keyboard search work', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('A Signal in the Rain')
  await page.getByRole('button', { name: 'Next featured movie' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('The Last Ferry')
  await page.getByRole('button', { name: 'Upcoming' }).click()
  await expect(page.locator('.film-link').first()).toBeVisible()
  await page.keyboard.press('/')
  const search = page.getByRole('searchbox', { name: 'Movie title' })
  await expect(search).toBeFocused()
  await search.fill('Orbit Zero')
  await search.press('Enter')
  await expect(page.locator('.film-link')).toHaveCount(1)
  await page.locator('.film-link').click()
  await expect(page).toHaveTitle('Orbit Zero · Cinegrapher')
  await expect(page.getByRole('heading', { name: 'Watch-Worthy Meter' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Must Watch' })).toBeDisabled()
  await expect(page.getByRole('heading', { name: 'Similar movies' })).toBeVisible()
})

test('switching regions updates voting eligibility and a guest can open login', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'View details' }).click()
  await expect(page.getByText(/Voting opens on .* in IN/)).toBeVisible()
  await page.getByLabel('Release region').selectOption('US')
  await page.locator('.meter-status').getByRole('link', { name: 'Log in' }).click()
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  await page.getByRole('link', { name: 'Create an account' }).click()
  await expect(page.locator('select[name=region]')).toHaveValue('US')
})

test('mood mode, runtime and era stay in sync across navigation', async ({ page }) => {
  await page.goto('/moods?mood=sad&mode=change&language=ta&max_minutes=100')
  await expect(page.getByRole('heading', { name: 'From sad to happy' })).toBeVisible()
  const runtime = page.getByRole('combobox', { name: 'Available time' })
  await expect(runtime).toHaveValue('100')
  await expect(page.locator('.film-pick h2')).toHaveText('Borrowed June')
  await runtime.selectOption('90')
  await expect(page.getByText('No films match these choices')).toBeVisible()
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await page.getByRole('combobox', { name: 'Era', exact: true }).selectOption('1990s')
  await expect(page.getByText('No films match these choices')).toBeVisible()
  await page.goBack()
  await expect(page.locator('.film-pick h2').first()).toHaveText('Borrowed June')
})

test('browse recovers from a catalogue error and an empty query', async ({ page }) => {
  await page.route('**/api/v1/movies/?*', route => route.fulfill({ status: 503 }), { times: 1 })
  await page.goto('/browse?q=missing-film-123456')
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByText('No movies found here.')).toBeVisible()
  await page.getByRole('link', { name: 'Clear filters' }).click()
  await expect(page.locator('.film-link').first()).toBeVisible()
})

test('navigation and mood controls fit on small screens', async ({ page }) => {
  await page.goto('/moods')
  await expect(page.locator('.film-pick').first()).toBeVisible()
  for (const width of [320, 390, 640, 768, 821, 1024, 1440]) {
    await page.setViewportSize({ width, height: 864 })
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    expect(overflow, 'Width ' + width).toBe(0)
  }
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('link', { name: 'For you' }).click()
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
})
