import { expect, test } from '@playwright/test'

const widthCases = [320, 390, 641, 760, 768, 920, 921, 1280, 1905, 2250]

test('Matinée and the Cinema Club wallpaper are active outside the preview', async ({ page }) => {
  await page.goto('/')
  const wallpaper = page.locator('.cinema-club')
  await expect(wallpaper).toHaveCSS('position', 'fixed')
  await expect(wallpaper).toHaveCSS('pointer-events', 'none')
  await expect(wallpaper.locator('pattern')).toHaveCount(1)
  await expect(page.locator('.brand svg').first()).toHaveCSS('color', 'rgb(185, 45, 18)')
  await expect(page.locator('.studio-bar')).toHaveCount(0)
  await page.getByRole('link', { name: 'Moods', exact: true }).click()
  await expect(page.locator('.mood-page')).toBeVisible()
  await expect(wallpaper).toBeInViewport()
})

test('every spotlight poster stays in frame and selects the correct film', async ({ page }) => {
  await page.goto('/')
  const posters = page.locator('.slide-poster')
  await expect(posters.first()).toBeVisible()
  await page.evaluate(() => document.fonts.ready)
  for (const width of widthCases) {
    await page.setViewportSize({ width, height: 900 })
    const fits = await page.locator('.spotlight').evaluate(hero => {
      const frame = hero.getBoundingClientRect()
      const controls = hero.querySelector('.slide-controls')!.getBoundingClientRect()
      const actions = hero.querySelector('.feature-actions > :last-child')!.getBoundingClientRect()
      return document.documentElement.scrollWidth <= innerWidth &&
        controls.left >= frame.left && controls.right <= frame.right && controls.bottom <= frame.bottom &&
        (controls.top >= actions.bottom || controls.left >= actions.right)
    })
    expect(fits, 'Spotlight at ' + width).toBe(true)
  }
  for (const poster of await posters.all()) {
    await poster.click()
    await expect(poster).toHaveAttribute('aria-pressed', 'true')
    await expect(page.locator('.feature-copy h1')).toHaveText((await poster.getAttribute('title'))!)
  }
  await page.keyboard.press('ArrowRight')
  await expect(posters.first()).toHaveAttribute('aria-pressed', 'true')
})

test('movie poster stays behind sharp content, including after scroll', async ({ page }) => {
  await page.route('**/api/v1/movies/*/similar/**', route => route.fulfill({ status: 503 }), { times: 1 })
  await page.goto('/')
  await page.getByRole('link', { name: 'View details' }).click()
  await expect(page.locator('.detail h1')).toBeVisible()
  await expect(page.locator('.movie-atmosphere')).toHaveCSS('position', 'fixed')
  for (const width of [390, 1360]) {
    await page.setViewportSize({ width, height: 840 })
    const styles = await page.evaluate(() => {
      const art = document.querySelector('.movie-atmosphere > :first-child')!
      const poster = document.querySelector('.detail .poster')!
      function source(container: Element) {
        const image = container.matches('img') ? container : container.querySelector('img')
        if (image) return image.getAttribute('src')
        return getComputedStyle(container.querySelector('.sprite')!).backgroundPosition
      }
      return {
        same: source(art) === source(poster), filter: getComputedStyle(art).filter,
        opacity: Number(getComputedStyle(art).opacity), foreground: getComputedStyle(poster).filter,
        overflow: document.documentElement.scrollWidth - innerWidth,
      }
    })
    expect(styles.same).toBe(true)
    expect(styles.filter).toContain('blur(')
    expect(styles.opacity).toBeGreaterThan(0)
    expect(styles.opacity).toBeLessThan(1)
    expect(styles.foreground).toBe('none')
    expect(styles.overflow).toBe(0)
  }
  await page.getByRole('link', { name: 'Ratings & reviews' }).click()
  await expect(page.locator('#community')).toBeInViewport()
  await expect(page.locator('.movie-atmosphere')).toBeInViewport()
  await expect(page.locator('.movie-page .film-link').first()).toBeVisible()
})
