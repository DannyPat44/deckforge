import { useEffect, useState } from 'react'
import type { Card } from '../types'
import { searchCards } from '../api/client'

interface Props {
  onCreate: (name: string, commander: string | null) => Promise<void>
  onClose: () => void
}

const SEARCH_DELAY_MS = 250

const isCommander = (card: Card) =>
  /legendary.*creature/i.test(card.type_line ?? '') || /can be your commander/i.test(card.oracle_text ?? '')

/** Starts a deck the way most decks start: from a commander, with the name filled in from it. */
export default function NewDeckModal({ onCreate, onClose }: Props) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<Card[]>([])
  const [commander, setCommander] = useState<Card | null>(null)
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!query.trim() || commander) {
      setResults([])
      return
    }
    const timer = window.setTimeout(() => {
      searchCards(query, 8, true)
        .then((cards) => setResults(cards.filter(isCommander)))
        .catch(() => setResults([]))
    }, SEARCH_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [query, commander])

  const pick = (card: Card) => {
    setCommander(card)
    if (!name.trim()) setName(card.name.split(' // ')[0])
  }

  const submit = async () => {
    if (!name.trim()) {
      setError('Name the deck first.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await onCreate(name.trim(), commander?.name ?? null)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-panel new-deck-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="new-deck-title"
        onClick={(e) => e.stopPropagation()}
      >
        <button className="modal-close" onClick={onClose} aria-label="Close">
          ×
        </button>
        <h2 id="new-deck-title">New deck</h2>

        {error && <p className="error">{error}</p>}

        <label className="field">
          <span>Commander</span>
          {commander ? (
            <span className="picked-commander">
              {commander.name}
              <button className="link-button" onClick={() => setCommander(null)}>
                Change
              </button>
            </span>
          ) : (
            <input
              className="theme-input"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search for a legendary creature…"
              autoFocus
            />
          )}
        </label>
        {results.length > 0 && (
          <ul className="commander-results" aria-label="Commanders">
            {results.map((card) => (
              <li key={card.name}>
                <button onClick={() => pick(card)}>
                  <strong>{card.name}</strong>
                  <span>{card.type_line}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <p className="import-hint">Optional. You can set or change the commander later.</p>

        <label className="field">
          <span>Deck name</span>
          <input
            className="theme-input"
            value={name}
            onChange={(e) => {
              setName(e.target.value)
              setError(null)
            }}
            onKeyDown={(e) => e.key === 'Enter' && !busy && submit()}
            placeholder="Deck name…"
          />
        </label>

        <div className="import-actions">
          <button onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button className="primary" onClick={submit} disabled={busy}>
            {busy ? 'Creating…' : 'Create deck'}
          </button>
        </div>
      </div>
    </div>
  )
}
