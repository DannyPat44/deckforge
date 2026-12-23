import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { DeckSummary, Friend } from '../types'
import {
  createDeck,
  deleteDeck,
  getWishlist,
  importNewDeck,
  importNewDeckFromMoxfield,
  listDecks,
  listFriends,
} from '../api/client'
import {
  bracketsInUse,
  COLORS,
  filterDecks,
  isStillBuilding,
  sortDecks,
  type BracketFilter,
  type DeckSort,
} from '../lib/deckList'
import { usePersistedChoice } from '../lib/usePersistedChoice'
import DeckTile from './DeckTile'
import ImportModal from './ImportModal'
import logo from '../assets/logo.svg'
import ManaCost from './ManaCost'
import NewDeckModal from './NewDeckModal'

type FriendWithCount = Friend & { borrowable: number | null }

// Search and color filters only earn their space once there is a list to search.
const FILTERS_FROM = 6

export default function DeckListView() {
  const [decks, setDecks] = useState<DeckSummary[] | null>(null)
  const [friends, setFriends] = useState<FriendWithCount[]>([])
  const [loadError, setLoadError] = useState<string | null>(null)
  const [modal, setModal] = useState<'new' | 'import' | null>(null)
  const [deleting, setDeleting] = useState<DeckSummary | null>(null)
  const [query, setQuery] = useState('')
  const [colors, setColors] = useState<string[]>([])
  const [bracket, setBracket] = useState<BracketFilter>('any')
  const [stillBuilding, setStillBuilding] = useState(false)
  const [sort, setSort] = usePersistedChoice<DeckSort>('deckforge.deckSort', ['recent', 'name'], 'recent')
  const navigate = useNavigate()

  const load = () => {
    setLoadError(null)
    listDecks()
      .then(setDecks)
      .catch((e) => setLoadError((e as Error).message))
  }

  useEffect(load, [])
  useEffect(() => {
    listFriends()
      .then((list) => {
        setFriends(list.map((f) => ({ ...f, borrowable: null })))
        for (const f of list) {
          getWishlist(f.key)
            .then((w) =>
              setFriends((prev) => prev.map((p) => (p.key === f.key ? { ...p, borrowable: w.cards.length } : p))),
            )
            .catch(() => {})
        }
      })
      .catch(() => setFriends([]))
  }, [])

  const shown = useMemo(
    () => (decks ? sortDecks(filterDecks(decks, { query, colors, bracket, stillBuilding }), sort) : []),
    [decks, query, colors, bracket, stillBuilding, sort],
  )
  const buildingCount = useMemo(() => (decks ?? []).filter(isStillBuilding).length, [decks])
  const brackets = useMemo(() => bracketsInUse(decks ?? []), [decks])
  const openDeck = (name: string) => navigate(`/decks/${encodeURIComponent(name)}`)
  const toggleColor = (c: string) => setColors((prev) => (prev.includes(c) ? prev.filter((x) => x !== c) : [...prev, c]))

  return (
    <div className="deck-list">
      <header className="home-header">
        <h1 className="brand">
          <img src={logo} alt="" width={40} height={40} />
          DeckForge
        </h1>
        <div className="home-actions">
          <button className="secondary" onClick={() => setModal('import')}>
            Import
          </button>
          <button className="primary" onClick={() => setModal('new')}>
            + New deck
          </button>
        </div>
      </header>

      {friends.length > 0 && (
        <section className="home-friends" aria-labelledby="borrow-heading">
          <div>
            <h2 id="borrow-heading">Borrow from friends</h2>
            <p className="section-hint">Cards your friends own that your decks still need.</p>
          </div>
          <div className="friend-cards">
            {friends.map((f) => (
              <Link key={f.key} className="friend-card" to={`/friends/${encodeURIComponent(f.key)}`}>
                <span className="friend-avatar" aria-hidden="true">
                  {f.name.slice(0, 1).toUpperCase()}
                </span>
                <span>
                  <strong>{f.name}</strong>
                  <span className="friend-card-count">
                    {f.borrowable === null
                      ? 'See what they can lend'
                      : `${f.borrowable} card${f.borrowable === 1 ? '' : 's'} you could borrow`}
                  </span>
                </span>
              </Link>
            ))}
          </div>
        </section>
      )}

      {loadError && (
        <div className="error" role="alert">
          Couldn’t load your decks: {loadError}{' '}
          <button className="link-button" onClick={load}>
            Try again
          </button>
        </div>
      )}

      {decks === null && !loadError && <p className="empty-hint">Loading decks…</p>}

      {decks?.length === 0 && (
        <section className="home-empty">
          <h2>Start your first deck</h2>
          <p>Pick a commander and build from there, or bring in a deck you already have.</p>
          <div className="home-actions">
            <button className="primary" onClick={() => setModal('new')}>
              + New deck
            </button>
            <button className="secondary" onClick={() => setModal('import')}>
              Import from Moxfield or a list
            </button>
          </div>
        </section>
      )}

      {decks && decks.length > 0 && (
        <section aria-labelledby="your-decks">
          <div className="home-toolbar">
            <h2 id="your-decks">
              Your decks <span className="count">{decks.length}</span>
            </h2>
            {decks.length >= FILTERS_FROM && (
              <>
                <input
                  className="home-search"
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search decks or commanders"
                  aria-label="Search decks or commanders"
                />
                <div className="color-filter" role="group" aria-label="Filter by color">
                  {COLORS.map((c) => (
                    <button
                      key={c}
                      aria-pressed={colors.includes(c)}
                      aria-label={`Only decks with ${c}`}
                      onClick={() => toggleColor(c)}
                    >
                      <ManaCost cost={`{${c}}`} />
                    </button>
                  ))}
                </div>
              </>
            )}
            {(buildingCount > 0 || stillBuilding) && (
              <button
                className="filter-toggle"
                aria-pressed={stillBuilding}
                onClick={() => setStillBuilding(!stillBuilding)}
              >
                Still building <span className="count">{buildingCount}</span>
              </button>
            )}
            {brackets.length > 0 && (
              <select
                value={String(bracket)}
                onChange={(e) => {
                  const v = e.target.value
                  setBracket(v === 'any' || v === 'none' ? v : Number(v))
                }}
                aria-label="Filter by bracket"
              >
                <option value="any">Any bracket</option>
                {brackets.map((b) => (
                  <option key={b} value={b}>
                    Bracket {b}
                  </option>
                ))}
                <option value="none">No bracket set</option>
              </select>
            )}
            <select value={sort} onChange={(e) => setSort(e.target.value as DeckSort)} aria-label="Sort decks">
              <option value="recent">Recently edited</option>
              <option value="name">Name</option>
            </select>
          </div>

          {shown.length === 0 ? (
            <p className="empty-hint">
              No decks match.{' '}
              <button
                className="link-button"
                onClick={() => {
                  setQuery('')
                  setColors([])
                  setBracket('any')
                  setStillBuilding(false)
                }}
              >
                Clear filters
              </button>
            </p>
          ) : (
            <div className="deck-grid">
              {shown.map((d) => (
                <DeckTile key={d.name} deck={d} onDelete={setDeleting} />
              ))}
            </div>
          )}
        </section>
      )}


      {modal === 'new' && (
        <NewDeckModal
          onClose={() => setModal(null)}
          onCreate={async (name, commander) => {
            await createDeck(name, commander)
            openDeck(name)
          }}
        />
      )}

      {modal === 'import' && (
        <ImportModal
          title="Import a deck"
          showNameField
          onClose={() => setModal(null)}
          onSubmit={async ({ name, text, url }) => {
            const deck = url ? await importNewDeckFromMoxfield(name!, url) : await importNewDeck(name!, text!)
            openDeck(deck.name)
          }}
        />
      )}

      {deleting && (
        <ConfirmDelete
          deck={deleting}
          onCancel={() => setDeleting(null)}
          onConfirm={async () => {
            await deleteDeck(deleting.name)
            setDeleting(null)
            load()
          }}
        />
      )}
    </div>
  )
}

function ConfirmDelete({
  deck,
  onCancel,
  onConfirm,
}: {
  deck: DeckSummary
  onCancel: () => void
  onConfirm: () => Promise<void>
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const confirm = async () => {
    setBusy(true)
    try {
      await onConfirm()
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <div
        className="modal-panel confirm-modal"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-delete-title"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="confirm-delete-title">Delete “{deck.name}”?</h2>
        <p>Its version history is kept, so Claude can restore it later.</p>
        {error && <p className="error">{error}</p>}
        <div className="import-actions">
          <button onClick={onCancel} disabled={busy} autoFocus>
            Cancel
          </button>
          <button className="danger" onClick={confirm} disabled={busy}>
            {busy ? 'Deleting…' : 'Delete deck'}
          </button>
        </div>
      </div>
    </div>
  )
}
