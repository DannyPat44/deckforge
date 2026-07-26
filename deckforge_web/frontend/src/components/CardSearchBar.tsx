import { useEffect, useRef, useState } from 'react'
import type { Card } from '../types'
import { searchCards } from '../api/client'
import ManaCost from './ManaCost'

interface Props {
  onAdd: (card: Card) => void
  placeholder?: string
}

export default function CardSearchBar({ onAdd, placeholder }: Props) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<Card[]>([])
  const [open, setOpen] = useState(false)
  const debounceRef = useRef<number | undefined>(undefined)

  useEffect(() => {
    if (!query.trim()) {
      setResults([])
      return
    }
    window.clearTimeout(debounceRef.current)
    debounceRef.current = window.setTimeout(async () => {
      try {
        const cards = await searchCards(query)
        setResults(cards)
        setOpen(true)
      } catch {
        setResults([])
      }
    }, 250)
    return () => window.clearTimeout(debounceRef.current)
  }, [query])

  const pick = (card: Card) => {
    onAdd(card)
    setQuery('')
    setResults([])
    setOpen(false)
  }

  return (
    <div className="card-search">
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onFocus={() => results.length > 0 && setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 150)}
        placeholder={placeholder ?? 'Search cards to add…'}
      />
      {open && results.length > 0 && (
        <div className="card-search-results">
          {results.map((c) => (
            <button key={c.name_key} className="card-search-result" onClick={() => pick(c)}>
              {c.image_url ? (
                <img src={c.image_url} alt={c.name} />
              ) : (
                <div className="card-thumb-placeholder small">{c.name[0]}</div>
              )}
              <span>
                {c.name} <ManaCost cost={c.mana_cost} />
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
