import { expect, test, type Page } from '@playwright/test'

// Every test shares one backend, so each makes its own uniquely named deck.
let counter = 0
const uniqueName = (prefix: string) => `${prefix} ${Date.now()}-${counter++}`

const deckRow = (page: Page, name: string) => page.locator('.deck-row').filter({ hasText: name })

async function createDeck(page: Page, name: string) {
  await page.goto('/')
  await page.getByPlaceholder('New deck name…').fill(name)
  await page.getByRole('button', { name: 'New Deck' }).click()
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()
}

test('New Deck opens the new deck and lists it on the home page', async ({ page }) => {
  const name = uniqueName('Created deck')
  await createDeck(page, name)

  await page.goto('/')
  await expect(deckRow(page, name)).toBeVisible()

  await deckRow(page, name).click()
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()
})

test('New Deck with no name says what is missing', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'New Deck' }).click()

  await expect(page.getByText('Name the deck first.')).toBeVisible()
  await expect(page.getByPlaceholder('New deck name…')).toBeFocused()
})

test('a checkpoint shows up in the version history', async ({ page }) => {
  await createDeck(page, uniqueName('History deck'))

  await page.getByRole('button', { name: 'History' }).click()
  await page.getByLabel('Checkpoint name').fill('before the rebuild')
  await page.getByRole('button', { name: 'Save checkpoint' }).click()

  await expect(page.locator('.history-list')).toContainText('before the rebuild')
})

test('deleting a deck removes it from the home page', async ({ page }) => {
  const name = uniqueName('Doomed deck')
  await createDeck(page, name)
  await page.goto('/')

  page.once('dialog', (dialog) => dialog.accept())
  await page.getByRole('button', { name: `Delete ${name}` }).click()

  await expect(deckRow(page, name)).toHaveCount(0)
})
