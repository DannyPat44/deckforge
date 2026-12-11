import type { Card } from '../types'
import { isRoom } from '../lib/cardStats'

interface Props {
  card: Card
  src: string
  alt?: string
}

/** A card's picture, turned on its side if that's how the card is read. */
export default function CardImage({ card, src, alt = '' }: Props) {
  return (
    <div className={`card-image ${isRoom(card) ? 'sideways' : ''}`}>
      <img src={src} alt={alt} />
    </div>
  )
}
