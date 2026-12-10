import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Card, DeckLine } from '../types.ts'
import { artCropUrl, deckPrice } from './deckHeader.ts'

const card = (fields: Partial<Card>) => fields as Card

test('art crop url is built from the scryfall id', () => {
  assert.equal(
    artCropUrl(card({ scryfall_id: '85eaf5e7-77dc' })),
    'https://cards.scryfall.io/art_crop/front/8/5/85eaf5e7-77dc.jpg',
  )
})

test('no art without a resolved card', () => {
  assert.equal(artCropUrl(null), null)
  assert.equal(artCropUrl(card({ scryfall_id: null })), null)
})

test('deck price counts every copy and skips unpriced cards', () => {
  const lines: DeckLine[] = [
    { name: 'A', qty: 2, card: card({ price_usd: '1.50' }) },
    { name: 'B', qty: 1, card: card({ price_usd: null }) },
    { name: 'C', qty: 1, card: null },
  ]
  assert.equal(deckPrice(lines), 3)
})
