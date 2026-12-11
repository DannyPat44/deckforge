import { useEffect, useState } from 'react'
import type { Availability, Card, DeckLine, Replacement } from '../types'
import { findReplacements } from '../api/client'
import AvailabilityIcon from './AvailabilityIcon'
import ManaCost from './ManaCost'

interface Props {
  deckName: string
  label: string
  candidates: DeckLine[]
  availability?: Record<string, Availability>
  onPick: (name: string) => void
}

interface Option {
  name: string
  card: Card | null
  source?: Availability
}

export default function ReplacementPicker({ deckName, label, candidates, availability, onPick }: Props) {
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

  const options: Option[] = searching
    ? (found ?? []).map(({ card, status, detail }) => ({ name: card.name, card, source: { status, detail } }))
    : candidates.map((l) => ({ name: l.name, card: l.card, source: availability?.[l.name] }))

  return (
    <div className="card-search swap-search">
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 150)}
        placeholder="Choose or search for a replacement…"
        aria-label={label}
      />
      {open && (searching || options.length > 0) && (
        <div className="card-search-results">
          {!searching && <p className="swap-search-hint">On your swap-in list</p>}
          {searching && options.length === 0 && (
            <p className="swap-search-hint">{found ? 'No cards found' : 'Searching…'}</p>
          )}
          {options.map(({ name, card, source }) => (
            <button key={name} className="card-search-result" onClick={() => onPick(name)}>
              {card?.image_url ? (
                <img src={card.image_url} alt="" />
              ) : (
                <div className="card-thumb-placeholder small">{name[0]}</div>
              )}
              <span>
                {name} <ManaCost cost={card?.mana_cost ?? null} />
                <span className="swap-source">
                  <AvailabilityIcon availability={source} />
                  {[source?.detail, card?.price_usd && `$${card.price_usd}`].filter(Boolean).join(' · ')}
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
