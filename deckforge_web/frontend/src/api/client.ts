import type {
  Card,
  ClaudeCommandStatus,
  CurveStats,
  Deck,
  DeckAvailability,
  DeckCard,
  DeckDiff,
  DeckHistory,
  DeckSummary,
  DeckVersion,
  Friend,
  Replacement,
  SwapAction,
  Wishlist,
} from '../types'

const BASE = '/api'

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new ApiError(res.status, body.detail || `Request failed: ${res.status}`)
  }
  if (res.status === 204) return undefined as T
  return res.json()
}

export function listDecks(): Promise<DeckSummary[]> {
  return request('/decks')
}

export function createDeck(name: string, theme = ''): Promise<Deck> {
  return request('/decks', { method: 'POST', body: JSON.stringify({ name, theme }) })
}

export function getDeck(name: string): Promise<Deck> {
  return request(`/decks/${encodeURIComponent(name)}`)
}

export function getAvailability(name: string): Promise<DeckAvailability> {
  return request(`/decks/${encodeURIComponent(name)}/availability`)
}

export function getCurve(name: string): Promise<CurveStats | null> {
  return request(`/decks/${encodeURIComponent(name)}/curve`)
}

export function saveDeck(
  name: string,
  payload: {
    main: DeckCard[]
    side: DeckCard[]
    theme: string
    commander?: string | null
    // The revision these edits started from. A 409 means the deck has changed since.
    revision: string | null
    // Omit this (or pass undefined) to KEEP the deck's saved flag -- that is
    // what DeckSaveIn.assembled = None means on the backend. JSON.stringify
    // drops undefined keys, so the editor's autosave, which never sets it,
    // can't unbuild a deck. Only an explicit user toggle sends a boolean.
    assembled?: boolean
    // Saves deck context that breaks the required format instead of a 422.
    allow_invalid_context?: boolean
  },
): Promise<DeckSummary> {
  return request(`/decks/${encodeURIComponent(name)}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export function changeSwap(name: string, action: SwapAction): Promise<Deck> {
  return request(`/decks/${encodeURIComponent(name)}/swaps`, {
    method: 'POST',
    body: JSON.stringify(action),
  })
}

export function findReplacements(name: string, q: string): Promise<Replacement[]> {
  return request(`/decks/${encodeURIComponent(name)}/replacements?q=${encodeURIComponent(q)}`)
}

export function deleteDeck(name: string): Promise<{ deleted: string }> {
  return request(`/decks/${encodeURIComponent(name)}`, { method: 'DELETE' })
}

export function getDeckHistory(name: string): Promise<DeckHistory> {
  return request(`/decks/${encodeURIComponent(name)}/history`)
}

export function getDeckDiff(name: string, fromVersion: number, toVersion?: number): Promise<DeckDiff> {
  const to = toVersion === undefined ? '' : `&to_version=${toVersion}`
  return request(`/decks/${encodeURIComponent(name)}/history/diff?from_version=${fromVersion}${to}`)
}

export function restoreDeckVersion(name: string, version: number): Promise<Deck> {
  return request(`/decks/${encodeURIComponent(name)}/history/${version}/restore`, { method: 'POST' })
}

export function createCheckpoint(name: string, label: string): Promise<DeckVersion> {
  return request(`/decks/${encodeURIComponent(name)}/history/checkpoint`, {
    method: 'POST',
    body: JSON.stringify({ label }),
  })
}

export function refreshDeck(name: string): Promise<Deck> {
  return request(`/decks/${encodeURIComponent(name)}/refresh`, { method: 'POST' })
}

export async function searchCards(q: string, limit = 15): Promise<Card[]> {
  if (!q.trim()) return []
  const data = await request<{ cards: Card[] }>(
    `/cards/search?q=${encodeURIComponent(q)}&limit=${limit}`,
  )
  return data.cards
}

export function getCard(name: string): Promise<Card> {
  return request(`/cards/${encodeURIComponent(name)}`)
}

export function cardImageUrl(name: string): string {
  return `${BASE}/cards/${encodeURIComponent(name)}/image`
}

export function importNewDeck(name: string, text: string): Promise<Deck> {
  return request('/decks/import', { method: 'POST', body: JSON.stringify({ name, text }) })
}

export function importNewDeckFromMoxfield(name: string, url: string): Promise<Deck> {
  return request('/decks/import-moxfield', {
    method: 'POST',
    body: JSON.stringify({ name, url }),
  })
}

export function importReplaceDeckFromMoxfield(name: string, url: string): Promise<Deck> {
  return request(`/decks/${encodeURIComponent(name)}/import-moxfield`, {
    method: 'PUT',
    body: JSON.stringify({ url }),
  })
}

export function importReplaceDeck(name: string, text: string): Promise<Deck> {
  return request(`/decks/${encodeURIComponent(name)}/import`, {
    method: 'PUT',
    body: JSON.stringify({ text }),
  })
}

// Moxfield's personal-decks dashboard, where "Import" lives once you're logged in.
export const MOXFIELD_IMPORT_URL = 'https://www.moxfield.com/decks/personal'

export async function exportDeckAndOpenMoxfield(name: string): Promise<void> {
  const res = await fetch(`${BASE}/decks/${encodeURIComponent(name)}/export`)
  if (!res.ok) throw new Error(`Export failed: ${res.status}`)
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${name}.txt`
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
  window.open(MOXFIELD_IMPORT_URL, '_blank', 'noopener')
}

export async function getManaSymbols(): Promise<Record<string, string>> {
  const data = await request<{ symbols: Record<string, string> }>('/mana-symbols')
  return data.symbols
}

export function startClaudeCommand(prompt: string, sessionId?: string): Promise<{ job_id: string }> {
  return request('/command', {
    method: 'POST',
    body: JSON.stringify({ prompt, session_id: sessionId }),
  })
}

export function getClaudeCommandStatus(jobId: string): Promise<ClaudeCommandStatus> {
  return request(`/command/${jobId}`)
}

export function cancelClaudeCommand(jobId: string): Promise<{ cancelled: boolean }> {
  return request(`/command/${jobId}`, { method: 'DELETE' })
}

export function listFriends(): Promise<Friend[]> {
  return request('/friends')
}

export function getWishlist(friend: string): Promise<Wishlist> {
  return request(`/friends/${encodeURIComponent(friend)}/wishlist`)
}

export function setWishlistCut(friend: string, name: string, cut: boolean): Promise<Wishlist> {
  return request(`/friends/${encodeURIComponent(friend)}/wishlist/cut`, {
    method: 'PUT',
    body: JSON.stringify({ name, cut }),
  })
}
