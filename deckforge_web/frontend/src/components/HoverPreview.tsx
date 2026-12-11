import { useLayoutEffect, useRef } from 'react'
import type { Card } from '../types'

const WIDTH = 250
const HEIGHT = 350
const GAP = 24

/** The hovered card's picture, beside the pointer and kept inside the window. */
export default function HoverPreview({ card }: { card: Card | null }) {
  const image = useRef<HTMLImageElement>(null)
  const pointer = useRef({ x: 0, y: 0 })

  useLayoutEffect(() => {
    const place = () => {
      if (!image.current) return
      const { x, y } = pointer.current
      const left = x + GAP + WIDTH > window.innerWidth ? x - GAP - WIDTH : x + GAP
      const top = Math.max(8, Math.min(y - HEIGHT / 3, window.innerHeight - HEIGHT - 8))
      image.current.style.transform = `translate(${left}px, ${top}px)`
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
  return <img ref={image} key={card.image_url} className="hover-preview" src={card.image_url} alt="" />
}
