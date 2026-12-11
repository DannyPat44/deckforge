import { useEffect, useState } from 'react'
import type { Replacement } from '../types'
import { findReplacements } from '../api/client'
import AvailabilityIcon from './AvailabilityIcon'
import ManaCost from './ManaCost'

interface Props {
  deckName: string
  label: string
  onPick: (name: string) => void
}

export default function ReplacementPicker({ deckName, label, onPick }: Props) {
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<Replacement[] | null>(null)
  const [open, setOpen] = useState(false)
  const searching = query.trim() !== ''

  useEffect(() => {
    setFound(null)
    if (!query.trim()) return
    let cancelled = false
    const timer = window.setTimeout(() => {
      findReplacements(deckName, query)
        .then((r) => !cancelled && setFound(r))
        .catch(() => !cancelled && setFound([]))
    }, 250)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [deckName, query])

  return (
    <div className="card-search swap-search">
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 150)}
        placeholder="Search for a replacement…"
        aria-label={label}
      />
      {open && searching && (
        <div className="card-search-results">
          {!found?.length && (
            <p className="swap-search-hint">{found ? 'No cards found' : 'Searching…'}</p>
          )}
          {found?.map(({ card, status, detail }) => (
            <button key={card.name} className="card-search-result" onClick={() => onPick(card.name)}>
              {card.image_url ? (
                <img src={card.image_url} alt="" />
              ) : (
                <div className="card-thumb-placeholder small">{card.name[0]}</div>
              )}
              <span>
                {card.name} <ManaCost cost={card.mana_cost} />
                <span className="swap-source">
                  <AvailabilityIcon availability={{ status, detail }} />
                  {[detail, card.price_usd && `$${card.price_usd}`].filter(Boolean).join(' · ')}
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
