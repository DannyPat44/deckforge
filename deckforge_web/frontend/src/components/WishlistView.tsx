import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { Card, Wishlist, WishlistCard, WishlistWant } from '../types'
import { getWishlist, setWishlistCut } from '../api/client'
import CopyNameButton from './CopyNameButton'
import HoverPreview, { type Preview } from './HoverPreview'

/** Every card your decks could borrow from one friend. */
export default function WishlistView() {
  const { friend = '' } = useParams()
  const [list, setList] = useState<Wishlist | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [preview, setPreview] = useState<Preview | null>(null)

  useEffect(() => {
    getWishlist(friend)
      .then(setList)
      .catch((e: Error) => setError(e.message))
  }, [friend])

  if (error) return <p className="error">{error}</p>
  if (!list) return <p>Loading…</p>

  const cut = (name: string, isCut: boolean) => {
    setPreview(null)
    setWishlistCut(friend, name, isCut)
      .then(setList)
      .catch((e: Error) => setError(e.message))
  }

  const copies = (c: WishlistCard) => Math.min(c.friend_copies, c.wants.reduce((sum, w) => sum + w.qty, 0))
  const total = list.cards.reduce((sum, c) => sum + copies(c) * (parseFloat(c.card?.price_usd ?? '') || 0), 0)

  const copyList = () => {
    const text = list.cards.map((c) => `${copies(c)} ${c.name}`).join('\n')
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    })
  }

  const row = (c: WishlistCard, isCut: boolean) => (
    <WishlistRow
      key={c.name}
      item={c}
      friend={list.friend}
      action={isCut ? 'Restore' : 'Cut'}
      onAction={() => cut(c.name, !isCut)}
      onHover={(card) => setPreview(card && { card })}
    />
  )

  return (
    <div className="wishlist">
      <Link className="back-link" to="/">
        ← Decks
      </Link>
      <header className="wishlist-header">
        <div>
          <h1>Borrow from {list.friend}</h1>
          <p className="wishlist-summary">
            {list.cards.length} {list.cards.length === 1 ? 'card' : 'cards'} · ${total.toFixed(2)} to buy instead
          </p>
        </div>
        {list.cards.length > 0 && <button onClick={copyList}>{copied ? 'Copied' : 'Copy list'}</button>}
      </header>

      {list.cards.length === 0 && (
        <p className="empty-hint">Nothing to borrow: your decks don't need any card {list.friend} has.</p>
      )}
      <div className="wishlist-rows">{list.cards.map((c) => row(c, false))}</div>

      {list.cut.length > 0 && (
        <details className="wishlist-cut">
          <summary>Cut ({list.cut.length})</summary>
          <div className="wishlist-rows">{list.cut.map((c) => row(c, true))}</div>
        </details>
      )}
      <HoverPreview preview={preview} />
    </div>
  )
}

interface RowProps {
  item: WishlistCard
  friend: string
  action: 'Cut' | 'Restore'
  onAction: () => void
  onHover: (card: Card | null) => void
}

function WishlistRow({ item, friend, action, onAction, onHover }: RowProps) {
  const wanted = item.wants.reduce((sum, w) => sum + w.qty, 0)
  return (
    <div className="wishlist-row">
      <div className="wishlist-name">
        <span onMouseEnter={() => onHover(item.card)} onMouseLeave={() => onHover(null)}>
          {item.name}
        </span>
        <CopyNameButton name={item.name} />
      </div>
      <span className={`wishlist-copies ${wanted > item.friend_copies ? 'short' : ''}`}>
        {friend} has {item.friend_copies}
        {wanted > item.friend_copies && `, ${wanted} wanted`}
      </span>
      <div className="wishlist-wants">
        {item.wants.map((w) => (
          <Link
            key={`${w.deck}|${w.board}`}
            className="wishlist-want"
            to={`/decks/${encodeURIComponent(w.deck)}`}
            data-tip={w.detail}
          >
            {w.qty > 1 && `${w.qty}× `}
            {w.deck}
            {notes(w).map((note) => (
              <span key={note} className="wishlist-note">
                {note}
              </span>
            ))}
          </Link>
        ))}
      </div>
      <span className="wishlist-price">{item.card?.price_usd ? `$${item.card.price_usd}` : ''}</span>
      <button className="link-button" onClick={onAction}>
        {action}
      </button>
    </div>
  )
}

function notes(want: WishlistWant): string[] {
  return [
    want.board === 'side' ? 'considering' : want.built ? 'in the 100' : null,
    want.built ? null : 'not built',
    want.status === 'in_use' ? 'yours is in use' : null,
  ].filter((n): n is string => n !== null)
}
