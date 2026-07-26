import type { Card } from '../types'
import ManaCost from './ManaCost'

interface Props {
  card: Card
  onClose: () => void
}

export default function CardDetailPanel({ card, onClose }: Props) {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
        <button className="modal-close" onClick={onClose} aria-label="Close">
          ×
        </button>
        <div className="modal-body">
          {card.image_url ? (
            <img className="modal-image" src={card.image_url} alt={card.name} />
          ) : (
            <div className="modal-image modal-image-placeholder">No image</div>
          )}
          <div className="modal-details">
            <h2>{card.name}</h2>
            <p className="modal-line">
              <ManaCost cost={card.mana_cost} /> &middot; {card.type_line}
            </p>
            {card.power && (
              <p className="modal-line">
                {card.power}/{card.toughness}
              </p>
            )}
            <p className="modal-oracle">{card.oracle_text}</p>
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
