import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { DeckSummary, Friend } from '../types'
import {
  createDeck,
  deleteDeck,
  importNewDeck,
  importNewDeckFromMoxfield,
  listDecks,
  listFriends,
} from '../api/client'
import ImportModal from './ImportModal'
import { summarizeContext } from '../lib/deckContext'

export default function DeckListView() {
  const [decks, setDecks] = useState<DeckSummary[]>([])
  const [friends, setFriends] = useState<Friend[]>([])
  const [newName, setNewName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [showImport, setShowImport] = useState(false)
  const nameInput = useRef<HTMLInputElement>(null)
  const navigate = useNavigate()

  const load = () => {
    listDecks()
      .then(setDecks)
      .catch((e) => setError(e.message))
  }

  useEffect(load, [])
  useEffect(() => {
    listFriends()
      .then(setFriends)
      .catch(() => setFriends([]))
  }, [])

  const handleCreate = async () => {
    if (!newName.trim()) {
      setError('Name the deck first.')
      nameInput.current?.focus()
      return
    }
    try {
      await createDeck(newName.trim())
      setNewName('')
      navigate(`/decks/${encodeURIComponent(newName.trim())}`)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const handleDelete = async (name: string) => {
    if (!confirm(`Delete deck "${name}"? Its history is kept, so Claude can restore it later.`)) return
    await deleteDeck(name)
    load()
  }

  return (
    <div className="deck-list">
      <h1>DeckForge</h1>
      {friends.length > 0 && (
        <nav className="friend-links">
          Borrow from:
          {friends.map((f) => (
            <Link key={f.key} to={`/friends/${encodeURIComponent(f.key)}`}>
              {f.name}
            </Link>
          ))}
        </nav>
      )}
      {error && <p className="error">{error}</p>}

      <div className="new-deck-form">
        <input
          ref={nameInput}
          value={newName}
          onChange={(e) => {
            setNewName(e.target.value)
            setError(null)
          }}
          onKeyDown={(e) => e.key === 'Enter' && handleCreate()}
          placeholder="New deck name…"
        />
        <button onClick={handleCreate}>New Deck</button>
        <button onClick={() => setShowImport(true)}>Import Deck</button>
      </div>

      {showImport && (
        <ImportModal
          title="Import a deck"
          showNameField
          onClose={() => setShowImport(false)}
          onSubmit={async ({ name, text, url }) => {
            const deck = url
              ? await importNewDeckFromMoxfield(name!, url)
              : await importNewDeck(name!, text!)
            navigate(`/decks/${encodeURIComponent(deck.name)}`)
          }}
        />
      )}

      <div className="deck-rows">
        {decks.length === 0 && <p className="empty-hint">No decks yet — create one above.</p>}
        {decks.map((d) => (
          <div key={d.name} className="deck-row" onClick={() => navigate(`/decks/${encodeURIComponent(d.name)}`)}>
            <div className="deck-row-main">
              <strong>{d.name}</strong>
              {d.assembled && (
                <span className="deck-built-badge" title="Built in paper — these cards are sleeved">
                  Built
                </span>
              )}
              {d.theme && <span className="deck-theme"> — {summarizeContext(d.theme)}</span>}
            </div>
            <div className="deck-row-right">
              <span>
                {d.main_count} main / {d.side_count} side
              </span>
              <button
                className="card-remove"
                aria-label={`Delete ${d.name}`}
                onClick={(e) => {
                  e.stopPropagation()
                  handleDelete(d.name)
                }}
              >
                ×
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
