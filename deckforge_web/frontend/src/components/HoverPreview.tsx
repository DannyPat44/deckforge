import { useLayoutEffect, useRef } from 'react'
import type { Card } from '../types'
import CardImage from './CardImage'

const GAP = 24
const MARGIN = 8

/** The hovered card's price and pictures of its sides, next to the pointer and kept inside the window. */
export default function HoverPreview({ card }: { card: Card | null }) {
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
  }, [card])

  if (!card?.image_url) return null
  return (
    <div ref={preview} key={card.image_url} className="hover-preview">
      <div className="hover-preview-sides">
        <CardImage card={card} src={card.image_url} />
        {card.back_image_url && <CardImage card={card} src={card.back_image_url} />}
      </div>
      {card.price_usd && <span className="hover-preview-price">${card.price_usd}</span>}
    </div>
  )
}
