import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { DeckSummary } from '../types.ts'
import { bracketsInUse, deckFlags, editedAgo, filterDecks, isStillBuilding, sortDecks } from './deckList.ts'

const deck = (fields: Partial<DeckSummary>): DeckSummary => ({
  name: 'Deck',
  theme: '',
  main_count: 100,
  side_count: 0,
  assembled: true,
  context_issues: [],
  revision: null,
  commanders: ['Boss'],
  commander_scryfall_id: null,
  color_identity: [],
  open_swaps: 0,
  updated_at: null,
  bracket: null,
  ...fields,
})

test('search matches deck names and commanders, ignoring case', () => {
  const decks = [deck({ name: 'Greed', commanders: ['Smaug the Magnificent'] }), deck({ name: 'Fae' })]
  assert.deepEqual(filterDecks(decks, { query: 'smaug' }).map((d) => d.name), ['Greed'])
  assert.deepEqual(filterDecks(decks, { query: 'FA' }).map((d) => d.name), ['Fae'])
})

test('color filter keeps decks that play every chosen color', () => {
  const decks = [
    deck({ name: 'Golgari', color_identity: ['B', 'G'] }),
    deck({ name: 'Mono black', color_identity: ['B'] }),
  ]
  assert.deepEqual(filterDecks(decks, { colors: ['B'] }).map((d) => d.name), ['Golgari', 'Mono black'])
  assert.deepEqual(filterDecks(decks, { colors: ['B', 'G'] }).map((d) => d.name), ['Golgari'])
})

test('bracket filter picks one bracket, or the decks that state none', () => {
  const decks = [deck({ name: 'Two', bracket: 2 }), deck({ name: 'Three', bracket: 3 }), deck({ name: 'Unset' })]
  assert.deepEqual(filterDecks(decks, { bracket: 3 }).map((d) => d.name), ['Three'])
  assert.deepEqual(filterDecks(decks, { bracket: 'none' }).map((d) => d.name), ['Unset'])
  assert.deepEqual(filterDecks(decks, { bracket: 'any' }).length, 3)
})

test('the bracket choices are the brackets in use, lowest first', () => {
  const decks = [deck({ bracket: 3 }), deck({ bracket: 2 }), deck({ bracket: 3 }), deck({})]
  assert.deepEqual(bracketsInUse(decks), [2, 3])
})

test('a deck is still being built while it is short of 100 cards or not built in paper', () => {
  assert.equal(isStillBuilding(deck({})), false)
  assert.equal(isStillBuilding(deck({ main_count: 99 })), true)
  assert.equal(isStillBuilding(deck({ assembled: false })), true)
  assert.equal(isStillBuilding(deck({ commanders: [], main_count: 60 })), false)
})

test('the still-building filter keeps only those decks', () => {
  const decks = [deck({ name: 'Done' }), deck({ name: 'Short', main_count: 87 }), deck({ name: 'Loose', assembled: false })]
  assert.deepEqual(filterDecks(decks, { stillBuilding: true }).map((d) => d.name), ['Short', 'Loose'])
  assert.equal(filterDecks(decks, { stillBuilding: false }).length, 3)
})

test('recent sort puts the last edited deck first and undated decks last', () => {
  const decks = [
    deck({ name: 'Old', updated_at: '2026-12-01T00:00:00+00:00' }),
    deck({ name: 'Undated' }),
    deck({ name: 'New', updated_at: '2026-12-20T00:00:00+00:00' }),
  ]
  assert.deepEqual(sortDecks(decks, 'recent').map((d) => d.name), ['New', 'Old', 'Undated'])
})

test('name sort ignores case', () => {
  const decks = [deck({ name: 'beta' }), deck({ name: 'Alpha' })]
  assert.deepEqual(sortDecks(decks, 'name').map((d) => d.name), ['Alpha', 'beta'])
})

test('flags call out swaps to review, a stale context and a short deck', () => {
  assert.deepEqual(deckFlags(deck({})), [])
  assert.deepEqual(
    deckFlags(deck({ open_swaps: 2, context_issues: ['x'], main_count: 87 })),
    ['2 swaps to review', 'Context needs update', '87 / 100 cards'],
  )
  assert.deepEqual(deckFlags(deck({ assembled: false })), ['Not built in paper'])
  assert.deepEqual(deckFlags(deck({ open_swaps: 1 })), ['1 swap to review'])
})

test('a deck with no commander is not held to 100 cards', () => {
  assert.deepEqual(deckFlags(deck({ commanders: [], main_count: 60 })), [])
})

test('edit times read as a person would say them', () => {
  const now = new Date('2026-12-23T12:00:00Z')
  assert.equal(editedAgo('2026-12-23T11:59:30Z', now), 'just now')
  assert.equal(editedAgo('2026-12-23T11:15:00Z', now), '45 minutes ago')
  assert.equal(editedAgo('2026-12-23T09:00:00Z', now), '3 hours ago')
  assert.equal(editedAgo('2026-12-22T09:00:00Z', now), 'yesterday')
  assert.equal(editedAgo('2026-12-18T12:00:00Z', now), '5 days ago')
  assert.equal(editedAgo('2026-10-02T12:00:00Z', now), 'Oct 2')
  assert.equal(editedAgo(null, now), null)
})
