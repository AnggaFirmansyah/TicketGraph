import { expect, test, type Page } from '@playwright/test'
import { createTicket, login } from './helpers'

// README pictures with sample data: npm run screenshots (set E2E_LLM=gemini to use the key from .env)
const save = (page: Page, name: string, fullPage = false) =>
  page.screenshot({ path: `../docs/screenshots/${name}.png`, fullPage, animations: 'disabled' })
const stopped = (page: Page) => expect(page.getByText('Agent sedang bekerja', { exact: false })).toBeHidden({ timeout: 90_000 })

test('screenshots', async ({ page }) => {
  test.setTimeout(400_000)
  await login(page)
  await createTicket(page, 'Undang auditor', 'Gimana cara mengundang auditor yang cuma bisa lihat data?')
  await expect(page.getByTestId('final-reply')).toBeVisible({ timeout: 90_000 })
  await save(page, '4-balasan-otomatis', true)
  await createTicket(page, 'Integrasi gagal 401', 'API gagal 401 pakai key sk-live-1234567890ABCDEFGH, tolong dicek')
  await stopped(page)
  await createTicket(page, 'Akun saya aneh', 'Ada yang masuk ke akun saya semalam dan kata sandinya berubah')
  await stopped(page)
  await createTicket(page, 'Jasa SEO murah', 'Kami jual backlink dan jasa SEO, order sekarang diskon 70%')
  await stopped(page)

  await createTicket(page, 'Ukuran salah', 'Pesanan 12345678 ukurannya salah, saya minta refund $250.')
  await expect(page.getByRole('button', { name: 'Setujui dan kirim' })).toBeVisible({ timeout: 90_000 })
  await save(page, '2-perlu-keputusan', true)
  await page.getByRole('button', { name: 'Setujui dan kirim' }).click()
  await expect(page.getByTestId('final-reply')).toBeVisible()
  await save(page, '3-disetujui', true)

  await page.goto('/')
  await expect(page.getByText('Jasa SEO murah')).toBeVisible()
  await save(page, '1-inbox')
  for (const [path, name] of [
    ['/kb', '5-knowledge-base'],
    ['/evals', '6-evaluasi'],
    ['/settings', '7-pengaturan'],
  ]) {
    await page.goto(path)
    await page.locator('.panel').last().waitFor()
    await expect(page.getByText('Memuat...')).toHaveCount(0)
    await save(page, name, path === '/evals')
  }

  await page.setViewportSize({ width: 375, height: 812 })
  await page.evaluate(() => localStorage.setItem('ticketgraph-theme', 'dark'))
  await page.goto('/')
  await expect(page.getByText('Jasa SEO murah')).toBeVisible()
  await save(page, '8-mobile-gelap')
})
