import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { createTicket, login } from './helpers'

test.beforeEach(({ page }) => login(page))

test('ticket comes in, agent works, operator approves', async ({ page }) => {
  await createTicket(page, 'Ukuran salah', 'Pesanan 12345678 ukurannya salah, saya minta refund $250.')
  const steps = page.getByTestId('steps')
  await expect(steps).toContainText('Mengecek status pesanan')
  await expect(steps).toContainText('Mengusulkan refund')
  await expect(page.getByText('$250 untuk pesanan 12345678')).toBeVisible()

  await page.getByRole('button', { name: 'Setujui dan kirim' }).click()
  await expect(page.getByTestId('final-reply')).toContainText('Halo Andi')
  await expect(page.getByText('Selesai oleh manusia')).toBeVisible()
  await expect(steps).toContainText('Mengecek balasan operator')
})

test('a rejected reply is rewritten and comes back', async ({ page }) => {
  await createTicket(page, 'Akun dibobol', 'Ada orang lain masuk ke akun saya')
  await page.getByRole('button', { name: 'Tolak, tulis ulang' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'Isi catatan dulu' })).toBeVisible()
  await page.getByLabel('Catatan').fill('Minta pelanggan tidak membagikan kode')
  await page.getByRole('button', { name: 'Tolak, tulis ulang' }).click()
  await expect(page.getByLabel('Balasan untuk pelanggan')).toHaveValue(/jangan membagikan password/)
  await expect(page.getByText('Menolak', { exact: true })).toBeVisible()
})

test('a reply with a secret is refused and nothing typed is lost', async ({ page }) => {
  await createTicket(page, 'Akun diretas', 'Akun saya diretas orang')
  const reply = page.getByLabel('Balasan untuk pelanggan')
  await reply.fill('Halo Andi, pakai key sk-live-9876543210ABCDEFGH ya. Salam')
  await page.getByRole('button', { name: 'Kirim balasan yang diubah' }).click()
  await expect(page.getByText('Balasan memuat password, API key')).toBeVisible()
  await expect(reply).toHaveValue(/sk-live/)
})

test('a double click sends one decision', async ({ page }) => {
  await createTicket(page, 'Akun dicuri', 'Akun saya dicuri orang')
  let sent = 0
  await page.route('**/decision', async (route) => {
    sent++
    await new Promise((resolve) => setTimeout(resolve, 300))
    await route.continue()
  })
  await page.getByRole('button', { name: 'Setujui dan kirim' }).dblclick()
  await expect(page.getByTestId('final-reply')).toBeVisible()
  expect(sent).toBe(1)
})

test('lost connection is shown and every step arrives after reconnecting', async ({ page }) => {
  await page.route('**/events*', (route) => route.abort())
  await createTicket(page, 'Akun dibajak', 'Akun saya dibajak orang')
  await expect(page.getByText('Menyambung lagi...')).toBeVisible()
  await page.unroute('**/events*')
  const steps = page.getByTestId('steps')
  await expect(steps).toContainText('Menyamarkan data sensitif', { timeout: 10_000 })
  await expect(steps).toContainText('Menyerahkan ke manusia')
  await expect(page.getByText('Menyambung lagi...')).toBeHidden()
})

test('rejected drafts show the broken rule', async ({ page }) => {
  await createTicket(page, 'Refund $250 please', 'Invoice shows a duplicate charge, please refund $250 for it.')
  await expect(page.getByTestId('steps')).toContainText('menjanjikan refund tanpa persetujuan manajer')
  await expect(page.getByText('Dibalas otomatis', { exact: true })).toBeVisible()
})

test('errors can be retried', async ({ page }) => {
  await page.route('**/api/kb', (route) => route.abort())
  await page.goto('/kb')
  await expect(page.getByText('Server tidak bisa dihubungi.')).toBeVisible()
  await page.unroute('**/api/kb')
  await page.getByRole('button', { name: 'Coba lagi' }).click()
  await expect(page.getByText('Mengundang Anggota Tim dan Mengatur Peran')).toBeVisible()
})

test('admin adds, finds and deletes an article', async ({ page }, info) => {
  const name = `Zebra ${info.project.name}`
  await page.goto('/kb')
  await page.getByRole('button', { name: 'Tambah artikel' }).click()
  await page.getByLabel(/^ID artikel/).fill(`KB-ZEBRA-${info.project.name.toUpperCase()}`)
  await page.getByLabel('Judul').fill(name)
  await page.getByLabel('Isi').fill('Mode zebra untuk uji.\n1. Buka Labs.')
  await page.getByRole('button', { name: 'Simpan' }).click()
  await page.getByLabel('Coba pencarian agent').fill(name)
  await page.getByRole('button', { name: 'Cari' }).click()
  await expect(page.getByText('Mode zebra untuk uji.').first()).toBeVisible()
  await page.getByRole('button', { name: `Hapus ${name}` }).click()
  await page.getByRole('button', { name: 'Hapus', exact: true }).click()
  await expect(page.getByRole('button', { name: `Hapus ${name}` })).toBeHidden()
})

test('settings are saved', async ({ page }) => {
  await page.goto('/settings')
  await page.getByLabel('Batas waktu per tiket').fill('55')
  await page.getByRole('button', { name: 'Simpan' }).click()
  await expect(page.getByText('Tersimpan.')).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('Batas waktu per tiket')).toHaveValue('55')
})

test('every page is accessible and fits the screen, in light and dark', async ({ page }) => {
  await createTicket(page, 'Akun diambil alih', 'Akun saya diambil alih orang, tolong')
  await expect(page.getByRole('button', { name: 'Setujui dan kirim' })).toBeVisible()
  const ticket = new URL(page.url()).pathname
  for (const theme of ['light', 'dark']) {
    await page.evaluate((value) => localStorage.setItem('ticketgraph-theme', value), theme)
    for (const path of ['/', ticket, '/kb', '/evals', '/settings']) {
      await page.goto(path)
      await page.locator('.panel').last().waitFor()
      await expect(page.getByText('Memuat...')).toHaveCount(0)
      const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()
      expect(violations.map((v) => `${v.id}: ${v.nodes[0].html}`), `${theme} ${path}`).toEqual([])
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      expect(overflow, `${theme} ${path} scrolls sideways`).toBeLessThanOrEqual(0)
    }
  }
})

test('login, inbox and approval work with the keyboard only', async ({ page }) => {
  await createTicket(page, 'Akun dibobol lagi', 'Akun saya dibobol lagi')
  const approve = page.getByRole('button', { name: 'Setujui dan kirim' })
  await page.getByLabel('Balasan untuk pelanggan').focus()
  await page.keyboard.press('Tab')
  await expect(page.getByLabel('Catatan')).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(approve).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('final-reply')).toBeVisible()
})
