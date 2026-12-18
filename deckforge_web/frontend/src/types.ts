export interface Card {
  name_key: string
  scryfall_id: string | null
  name: string
  mana_cost: string | null
  cmc: number | null
  type_line: string | null
  oracle_text: string | null
  colors: string[] | null
  color_identity: string[] | null
  power: string | null
  toughness: string | null
  rarity: string | null
  set: string | null
  set_name: string | null
  collector_number: string | null
  price_usd: string | null
  price_usd_foil: string | null
  scryfall_uri: string | null
  fetched_at: string
  price_updated_at: string
  image_url: string | null
  // Only on cards with a different card on the back.
  back_image_url: string | null
}

export interface DeckCard {
  name: string
  qty: number
  tags?: string[]
}

export interface DeckLine {
  name: string
  qty: number
  tags?: string[]
  card: Card | null
}

export interface Deck {
  name: string
  theme: string
  commander?: string | null
  // Physically built and sleeved. The API always sends this (DeckOut defaults
  // it to false), so it is required here even though a deck file spells "not
  // assembled" as the key simply being absent.
  assembled: boolean
  main: DeckLine[]
  side: DeckLine[]
  context_issues: string[]
  swaps: Swap[]
  // Which saved copy this is; sent back with edits so a stale one is refused.
  revision: string | null
}

export interface Swap {
  out: string
  // null on a rejected cut: the card stays in the deck.
  in: string | null
  reason: string
  status: 'proposed' | 'kept' | 'rejected'
}

export interface SwapAction {
  action: 'propose' | 'keep' | 'reject' | 'forget' | 'make'
  out: string
  in: string | null
  reason?: string
}

export interface Replacement extends Availability {
  card: Card
}

export interface DeckSummary {
  name: string
  theme: string
  main_count: number
  side_count: number
  assembled: boolean
  context_issues: string[]
  revision: string | null
}

export type BoardName = 'main' | 'side'

export type AvailabilityStatus = 'owned' | 'in_use' | 'ordered' | 'friend' | 'buy'

export interface Availability {
  status: AvailabilityStatus
  detail: string
}

export type DeckAvailability = Record<BoardName, Record<string, Availability>>

// Chances, with and without spells that can be played as lands.
export interface LandOdds {
  lands_only: number
  with_modal: number
}

export interface CurveStats {
  lands: number
  modal_lands: string[]
  becomes_land: string[]
  tapped_lands: { always: string[]; sometimes: string[] }
  average_mana_value: number
  median_mana_value: number
  total_mana_value: number
  by_mana_value: Record<string, { permanents: number; spells: number; on_curve: LandOdds | null }>
  colors: Record<string, { symbols: number; sources: number }>
  average_by_tag: Record<string, number>
  odds: (LandOdds & { label: string })[]
}

export interface ClaudeCommandStatus {
  status: 'running' | 'done' | 'cancelled'
  elapsed_seconds?: number | null
  result?: string | null
  cards_mentioned?: string[]
  session_id?: string | null
  cost_usd?: number | null
  duration_ms?: number | null
  is_error: boolean
}

export interface Friend {
  key: string
  name: string
}

export interface WishlistWant {
  deck: string
  board: BoardName
  qty: number
  built: boolean
  status: AvailabilityStatus
  detail: string
}

export interface WishlistCard {
  name: string
  friend_copies: number
  wants: WishlistWant[]
  card: Card | null
}

export interface Wishlist {
  friend: string
  cards: WishlistCard[]
  cut: WishlistCard[]
}

export interface DeckVersion {
  version: number
  saved_at: string | null
  source: string | null
  label: string | null
  edits: number
  restored_from: number | null
  main_count: number
  side_count: number
  commander: string | string[] | null
}

export interface DeckHistory {
  deck: string
  deleted: boolean
  current_version: number | null
  versions: DeckVersion[]
}

export interface BoardDiff {
  added: { name: string; qty: number }[]
  removed: { name: string; qty: number }[]
  qty_changed: { name: string; from: number; to: number }[]
}

export interface DeckDiff {
  from: DeckVersion
  to: DeckVersion
  main: BoardDiff
  side: BoardDiff
  tags_changed?: { name: string; added: string[]; removed: string[] }[]
  theme_changed?: boolean
  commander?: { from: string | string[] | null; to: string | string[] | null }
  assembled?: { from: boolean; to: boolean }
  summary: string
}
