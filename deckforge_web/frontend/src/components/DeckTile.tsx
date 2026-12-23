import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { DeckSummary } from '../types'
import { summarizeContext } from '../lib/deckContext'
import { artCropUrlForId } from '../lib/deckHeader'
import { deckFlags, editedAgo } from '../lib/deckList'
import ManaCost from './ManaCost'

interface Props {
  deck: DeckSummary
  onDelete: (deck: DeckSummary) => void
}

export default function DeckTile({ deck, onDelete }: Props) {
  const [menuOpen, setMenuOpen] = useState(false)
  const flags = deckFlags(deck)
  const edited = editedAgo(deck.updated_at)
  const commander = deck.commanders.map((c) => c.split(' // ')[0]).join(' & ')
  const summary = summarizeContext(deck.theme, 90)

  return (
    <article className="deck-tile">
      <div className="deck-tile-art">
        {deck.commander_scryfall_id && <img src={artCropUrlForId(deck.commander_scryfall_id)} alt="" loading="lazy" />}
        {deck.color_identity.length > 0 && (
          <ManaCost className="deck-tile-colors" cost={deck.color_identity.map((c) => `{${c}}`).join('')} />
        )}
      </div>
      <div className="deck-tile-body">
        <h3>
          {/* Stretched over the whole tile; the menu sits above it. */}
          <Link className="deck-tile-link" to={`/decks/${encodeURIComponent(deck.name)}`}>
            {deck.name}
          </Link>
        </h3>
        {commander && commander !== deck.name && <p className="deck-tile-commander">{commander}</p>}
        {summary && <p className="deck-tile-summary">{summary}</p>}
        {(deck.bracket !== null || flags.length > 0) && (
          <ul className="deck-tile-flags">
            {deck.bracket !== null && <li className="bracket">Bracket {deck.bracket}</li>}
            {flags.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        )}
        <div className="deck-tile-footer">
          <span className="deck-tile-meta">
            <span>
              {deck.main_count} cards{deck.side_count > 0 && ` · ${deck.side_count} considering`}
            </span>
            {edited && <span>Edited {edited}</span>}
          </span>
          <div className="deck-tile-menu">
            <button
              className="icon-button"
              aria-label={`More actions for ${deck.name}`}
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen(!menuOpen)}
              onBlur={(e) => !e.currentTarget.parentElement?.contains(e.relatedTarget) && setMenuOpen(false)}
            >
              ⋯
            </button>
            {menuOpen && (
              <div className="deck-tile-popover" role="menu">
                <button
                  role="menuitem"
                  className="danger"
                  onClick={() => {
                    setMenuOpen(false)
                    onDelete(deck)
                  }}
                >
                  Delete deck…
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </article>
  )
}
