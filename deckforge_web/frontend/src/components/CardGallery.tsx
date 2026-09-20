import { useEffect, useState } from 'react'
import type { Card } from '../types'
import { getCard } from '../api/client'
import CardDetailPanel from './CardDetailPanel'

interface Props {
  names: string[]
}

export default function CardGallery({ names }: Props) {
  const [cards, setCards] = useState<Card[]>([])
  const [detailCard, setDetailCard] = useState<Card | null>(null)

  useEffect(() => {
    let cancelled = false
    Promise.allSettled(names.map((n) => getCard(n))).then((results) => {
      if (cancelled) return
      const resolved = results
        .filter((r): r is PromiseFulfilledResult<Card> => r.status === 'fulfilled')
        .map((r) => r.value)
      // Two different names can fuzzy-resolve to the same card ("Atraxa" and
      // "Atraxa, Praetors' Voice"), which would duplicate the React key.
      setCards([...new Map(resolved.map((c) => [c.name_key, c])).values()])
    })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [names.join('|')])

  if (names.length === 0) return null

  return (
    <div className="card-gallery">
      {cards.map((card) => (
        <button
          key={card.name_key}
          className="card-gallery-item"
          onClick={() => setDetailCard(card)}
          title={card.name}
        >
          {card.image_url ? (
            <img src={card.image_url} alt={card.name} />
          ) : (
            <div className="card-thumb-placeholder">{card.name[0]}</div>
          )}
          <span>{card.name}</span>
        </button>
      ))}
      {detailCard && <CardDetailPanel card={detailCard} onClose={() => setDetailCard(null)} />}
    </div>
  )
}
