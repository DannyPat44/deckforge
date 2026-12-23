import { expect, test, type Page } from '@playwright/test'

// Every test shares one backend, so each makes its own uniquely named deck.
let counter = 0
const uniqueName = (prefix: string) => `${prefix} ${Date.now()}-${counter++}`

const deckTile = (page: Page, name: string) => page.locator('.deck-tile').filter({ hasText: name })

async function createDeck(page: Page, name: string) {
  await page.goto('/')
  await page.getByRole('button', { name: '+ New deck' }).first().click()
  await page.getByPlaceholder('Deck name…').fill(name)
  await page.getByRole('button', { name: 'Create deck' }).click()
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()
}

test('with no decks the home page offers both ways to start', async ({ page }) => {
  await page.route('**/api/decks', (route) => route.fulfill({ json: [] }))
  await page.goto('/')

  await expect(page.getByRole('heading', { name: 'Start your first deck' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Import from Moxfield or a list' })).toBeVisible()
})

test('a failed deck load says so and can be retried', async ({ page }) => {
  let calls = 0
  await page.route('**/api/decks', (route) =>
    calls++ === 0 ? route.fulfill({ status: 500, json: { detail: 'disk on fire' } }) : route.continue(),
  )
  await page.goto('/')

  await expect(page.getByRole('alert')).toContainText('disk on fire')
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('New deck opens the new deck, and its tile opens it again', async ({ page }) => {
  const name = uniqueName('Created deck')
  await createDeck(page, name)

  await page.goto('/')
  await deckTile(page, name).getByRole('link', { name }).click()
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()
})

test('New deck with no name says what is missing', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: '+ New deck' }).first().click()
  await page.getByRole('button', { name: 'Create deck' }).click()

  await expect(page.getByRole('dialog')).toContainText('Name the deck first.')
})

test('the most recently edited deck comes first', async ({ page }) => {
  const name = uniqueName('Newest deck')
  await createDeck(page, name)
  await page.goto('/')

  await expect(page.locator('.deck-tile').first()).toContainText(name)
})

test('search narrows the list once there are enough decks', async ({ page }) => {
  const names = Array.from({ length: 6 }, (_, i) => uniqueName(`Search ${i}`))
  for (const name of names) await createDeck(page, name)
  await page.goto('/')

  await page.getByRole('searchbox', { name: 'Search decks or commanders' }).fill(names[3])
  await expect(page.locator('.deck-tile')).toHaveCount(1)
  await expect(deckTile(page, names[3])).toBeVisible()
})

test('a checkpoint shows up in the version history', async ({ page }) => {
  await createDeck(page, uniqueName('History deck'))

  await page.getByRole('button', { name: 'History' }).click()
  await page.getByLabel('Checkpoint name').fill('before the rebuild')
  await page.getByRole('button', { name: 'Save checkpoint' }).click()

  await expect(page.locator('.history-list')).toContainText('before the rebuild')
})

test('deleting a deck asks first, then removes it', async ({ page }) => {
  const name = uniqueName('Doomed deck')
  await createDeck(page, name)
  await page.goto('/')

  await page.getByRole('button', { name: `More actions for ${name}` }).click()
  await page.getByRole('menuitem', { name: 'Delete deck…' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Cancel' }).click()
  await expect(deckTile(page, name)).toBeVisible()

  await page.getByRole('button', { name: `More actions for ${name}` }).click()
  await page.getByRole('menuitem', { name: 'Delete deck…' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Delete deck' }).click()
  await expect(deckTile(page, name)).toHaveCount(0)
})

const summary = (name: string, bracket: number | null) => ({
  name,
  theme: '',
  main_count: 100,
  side_count: 0,
  assembled: true,
  context_issues: [],
  revision: null,
  commanders: [],
  commander_scryfall_id: null,
  color_identity: [],
  open_swaps: 0,
  updated_at: null,
  bracket,
})

test('the bracket filter shows one bracket, or decks with none set', async ({ page }) => {
  await page.route('**/api/decks', (route) =>
    route.fulfill({ json: [summary('Casual', 2), summary('Tuned', 3), summary('Unsure', null)] }),
  )
  await page.goto('/')
  const filter = page.getByRole('combobox', { name: 'Filter by bracket' })

  await filter.selectOption({ label: 'Bracket 3' })
  await expect(page.locator('.deck-tile')).toHaveCount(1)
  await expect(deckTile(page, 'Tuned')).toContainText('Bracket 3')

  await filter.selectOption({ label: 'No bracket set' })
  await expect(page.locator('.deck-tile')).toHaveCount(1)
  await expect(deckTile(page, 'Unsure')).toBeVisible()
})

test('friends to borrow from sit above the deck list', async ({ page }) => {
  await page.route('**/api/friends', (route) => route.fulfill({ json: [{ key: 'chad', name: 'Chad' }] }))
  await page.route('**/api/friends/chad/wishlist', (route) =>
    route.fulfill({ json: { friend: 'chad', cards: [{}, {}, {}], cut: [] } }),
  )
  await page.goto('/')

  const friend = page.getByRole('link', { name: /Chad.*3 cards you could borrow/ })
  await expect(friend).toBeVisible()
  const friendTop = (await friend.boundingBox())!.y
  const decksTop = (await page.getByRole('heading', { name: /Your decks/ }).boundingBox())!.y
  expect(friendTop).toBeLessThan(decksTop)
})

test('Still building shows decks that are short or not built in paper', async ({ page }) => {
  const short = { ...summary('Short', null), commanders: ['Boss'], main_count: 99 }
  const loose = { ...summary('Loose', null), assembled: false }
  await page.route('**/api/decks', (route) => route.fulfill({ json: [summary('Done', null), short, loose] }))
  await page.goto('/')

  await page.getByRole('button', { name: 'Still building 2' }).click()

  await expect(page.locator('.deck-tile')).toHaveCount(2)
  await expect(deckTile(page, 'Short')).toContainText('99 / 100 cards')
  await expect(deckTile(page, 'Loose')).toContainText('Not built in paper')
})
