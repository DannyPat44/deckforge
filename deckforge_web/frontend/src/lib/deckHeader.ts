import type { Card, DeckLine } from '../types'

export function artCropUrl(card: Card | null): string | null {
  const id = card?.scryfall_id
  return id ? `https://cards.scryfall.io/art_crop/front/${id[0]}/${id[1]}/${id}.jpg` : null
}

export function deckPrice(lines: DeckLine[]): number {
  return lines.reduce((sum, l) => sum + l.qty * (parseFloat(l.card?.price_usd ?? '') || 0), 0)
}
