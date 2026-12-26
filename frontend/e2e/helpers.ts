import { expect, type Page } from '@playwright/test'

export async function login(page: Page) {
  await page.goto('/')
  await page.getByLabel('Email').fill('admin@ticketgraph.local')
  await page.getByLabel('Password').fill('e2e-test-password')
  await page.getByRole('button', { name: 'Masuk' }).click()
  await expect(page.getByRole('heading', { name: 'Inbox' })).toBeVisible()
}

export async function createTicket(page: Page, subject: string, body: string) {
  await page.goto('/')
  await page.getByRole('button', { name: 'Tiket baru' }).click()
  await page.getByLabel('Email pelanggan').fill('andi@example.com')
  await page.getByLabel('Nama pelanggan').fill('Andi')
  await page.getByLabel('Subjek').fill(subject)
  await page.getByLabel('Pesan pelanggan').fill(body)
  await page.getByRole('button', { name: 'Buat dan jalankan agent' }).click()
  await expect(page.getByRole('heading', { name: subject })).toBeVisible()
}
