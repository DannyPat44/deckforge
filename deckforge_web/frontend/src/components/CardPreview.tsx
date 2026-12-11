import type { Card } from '../types'
import ManaCost from './ManaCost'

export default function CardPreview({ card }: { card: Card | null }) {
  return (
    <div className="preview-block">
      {card?.image_url ? (
        <img src={card.image_url} alt={card.name} className="preview-image" />
      ) : (
        <div className="preview-image preview-image-placeholder">Hover a card to preview it</div>
      )}
      {card && (
        <div className="preview-info">
          <strong>{card.name}</strong>
          <ManaCost cost={card.mana_cost} />
          <span className="preview-price">
            {card.price_usd ? `$${card.price_usd}` : ''}
          </span>
        </div>
      )}
    </div>
  )
}
