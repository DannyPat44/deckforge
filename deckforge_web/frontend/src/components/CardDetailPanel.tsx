import { useState } from 'react'
import type { Card } from '../types'
import CardImage from './CardImage'
import ManaCost from './ManaCost'

interface Props {
  card: Card
  onClose: () => void
}

export default function CardDetailPanel({ card, onClose }: Props) {
  const [flipped, setFlipped] = useState(false)
  const twoSided = card.back_image_url !== null
  const image = flipped ? card.back_image_url : card.image_url
  const side = (text: string | null) =>
    (twoSided ? text?.split(' // ')[flipped ? 1 : 0] : text) ?? undefined

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
        <button className="modal-close" onClick={onClose} aria-label="Close">
          ×
        </button>
        <div className="modal-body">
          <div className="modal-card">
            {image ? (
              <CardImage card={card} src={image} alt={side(card.name)} />
            ) : (
              <div className="modal-image modal-image-placeholder">No image</div>
            )}
            {twoSided && (
              <button className="modal-flip" onClick={() => setFlipped(!flipped)}>
                ↻ Flip card
              </button>
            )}
          </div>
          <div className="modal-details">
            <h2>{side(card.name)}</h2>
            <p className="modal-line">
              {!flipped && card.mana_cost && (
                <>
                  <ManaCost cost={card.mana_cost} /> &middot;{' '}
                </>
              )}
              {side(card.type_line)}
            </p>
            {card.power && (
              <p className="modal-line">
                {card.power}/{card.toughness}
              </p>
            )}
            <p className="modal-oracle">{side(card.oracle_text)}</p>
            <p className="modal-line">
              {card.set_name} ({card.set?.toUpperCase()}) &middot; {card.rarity}
            </p>
            <p className="modal-line">
              ${card.price_usd ?? '—'} {card.price_usd_foil && `(foil: $${card.price_usd_foil})`}
            </p>
            {card.scryfall_uri && (
              <a href={card.scryfall_uri} target="_blank" rel="noreferrer">
                View on Scryfall
              </a>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
