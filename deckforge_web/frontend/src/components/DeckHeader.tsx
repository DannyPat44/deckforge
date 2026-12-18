import { useState } from 'react'
import type { Card, Deck } from '../types'
import { artCropUrl, deckPrice } from '../lib/deckHeader'
import ManaCost from './ManaCost'

interface Props {
  deck: Deck
  commander: Card | null
  savingAssembled: boolean
  refreshing: boolean
  exporting: boolean
  onBack: () => void
  onAssembledChange: (assembled: boolean) => void
  onRefresh: () => void
  onImport: () => void
  onExport: () => void
  onHistory: () => void
}

export default function DeckHeader({
  deck,
  commander,
  savingAssembled,
  refreshing,
  exporting,
  onBack,
  onAssembledChange,
  onRefresh,
  onImport,
  onExport,
  onHistory,
}: Props) {
  const art = artCropUrl(commander)
  const [loadedArt, setLoadedArt] = useState<string | null>(null)
  const cardCount = deck.main.reduce((sum, l) => sum + l.qty, 0)
  const price = deckPrice(deck.main)
  const identity = (commander?.color_identity ?? []).map((c) => `{${c}}`).join('')

  return (
    <header className="deck-hero">
      {art && (
        <img
          key={art}
          className={`deck-hero-art ${loadedArt === art ? 'loaded' : ''}`}
          src={art}
          alt=""
          onLoad={() => setLoadedArt(art)}
        />
      )}
      <div className="deck-hero-content">
        <button className="deck-hero-back" onClick={onBack}>
          ← Decks
        </button>
        <div className="deck-hero-title">
          <h1>{deck.name}</h1>
          {identity && <ManaCost cost={identity} />}
        </div>
        {commander && <p className="deck-hero-commander">{commander.name.split(' // ')[0]}</p>}
        <div className="deck-hero-footer">
          <div className="deck-hero-stats">
            <button
              className={`built-toggle ${deck.assembled ? 'active' : ''}`}
              onClick={() => onAssembledChange(!deck.assembled)}
              disabled={savingAssembled}
              aria-pressed={deck.assembled}
              aria-label="Built in paper"
              title={
                deck.assembled
                  ? 'Built in paper: purchase planning counts these cards as in use. Click to unmark.'
                  : 'Mark this deck as built in paper, so purchase planning counts its cards as in use.'
              }
            >
              {deck.assembled ? '✓ Built' : 'Mark as built'}
            </button>
            <span>{cardCount} cards</span>
            {price > 0 && <span>${Math.round(price).toLocaleString('en-US')}</span>}
          </div>
          <div className="deck-hero-actions">
            <button onClick={onRefresh} disabled={refreshing}>
              {refreshing ? 'Refreshing…' : 'Refresh prices'}
            </button>
            <button onClick={onHistory}>History</button>
            <button onClick={onImport}>Import</button>
            <button onClick={onExport} disabled={exporting}>
              {exporting ? 'Exporting…' : 'Export'}
            </button>
          </div>
        </div>
      </div>
    </header>
  )
}
