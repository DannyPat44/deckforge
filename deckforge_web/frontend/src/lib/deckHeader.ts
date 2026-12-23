import type { Card, DeckLine } from '../types'

export function artCropUrl(card: Card | null): string | null {
  return card?.scryfall_id ? artCropUrlForId(card.scryfall_id) : null
}

export function artCropUrlForId(id: string): string {
  return `https://cards.scryfall.io/art_crop/front/${id[0]}/${id[1]}/${id}.jpg`
}

export function deckPrice(lines: DeckLine[]): number {
  return lines.reduce((sum, l) => sum + l.qty * (parseFloat(l.card?.price_usd ?? '') || 0), 0)
}
