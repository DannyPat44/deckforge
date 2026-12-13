import { useLayoutEffect, useRef } from 'react'
import type { Card } from '../types'
import CardImage from './CardImage'

const GAP = 24
const MARGIN = 8

export interface Preview {
  card: Card
  // What would take the card's place, if it's being cut.
  replacement?: Card | null
}

/** Pictures and prices of the hovered card and its replacement, next to the pointer. */
export default function HoverPreview({ preview: shown }: { preview: Preview | null }) {
  const preview = useRef<HTMLDivElement>(null)
  const pointer = useRef({ x: 0, y: 0 })

  useLayoutEffect(() => {
    const place = () => {
      if (!preview.current) return
      const { x, y } = pointer.current
      const { offsetWidth: width, offsetHeight: height } = preview.current
      const fitsRight = x + GAP + width <= window.innerWidth
      const left = Math.max(MARGIN, fitsRight ? x + GAP : x - GAP - width)
      const top = Math.max(MARGIN, Math.min(y - height / 3, window.innerHeight - height - MARGIN))
      preview.current.style.transform = `translate(${left}px, ${top}px)`
    }
    const follow = (e: MouseEvent) => {
      pointer.current = { x: e.clientX, y: e.clientY }
      place()
    }
    place()
    window.addEventListener('mousemove', follow)
    return () => window.removeEventListener('mousemove', follow)
  }, [shown])

  const cards = [shown?.card, shown?.replacement].flatMap((c) => (c?.image_url ? [{ ...c, image_url: c.image_url }] : []))
  if (cards.length === 0) return null
  return (
    <div ref={preview} key={cards[0].name_key} className="hover-preview">
      {cards.map((card) => (
        <div className="hover-preview-card" key={card.name_key}>
          <div className="hover-preview-sides">
            <CardImage card={card} src={card.image_url} />
            {card.back_image_url && <CardImage card={card} src={card.back_image_url} />}
          </div>
          {card.price_usd && <span className="hover-preview-price">${card.price_usd}</span>}
        </div>
      ))}
    </div>
  )
}
