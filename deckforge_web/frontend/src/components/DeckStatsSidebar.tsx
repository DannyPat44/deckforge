import type { Card, DeckLine } from '../types'
import { manaCurve, colorBreakdown } from '../lib/cardStats'
import ManaCost from './ManaCost'

interface Props {
  mainboard: DeckLine[]
  previewCard: Card | null
}

export default function DeckStatsSidebar({ mainboard, previewCard }: Props) {
  const curve = manaCurve(mainboard)
  const colors = colorBreakdown(mainboard)
  const maxCurve = Math.max(1, ...curve.map((b) => b.count))
  const totalColor = colors.reduce((sum, c) => sum + c.count, 0) || 1

  return (
    <div className="stats-sidebar">
      <div className="preview-block">
        {previewCard?.image_url ? (
          <img src={previewCard.image_url} alt={previewCard.name} className="preview-image" />
        ) : (
          <div className="preview-image preview-image-placeholder">Hover a card to preview it</div>
        )}
        {previewCard && (
          <div className="preview-info">
            <strong>{previewCard.name}</strong>
            <ManaCost cost={previewCard.mana_cost} />
            <span className="preview-price">
              {previewCard.price_usd ? `$${previewCard.price_usd}` : ''}
            </span>
          </div>
        )}
      </div>

      <div className="stats-block">
        <h4>Mana Curve</h4>
        <div className="curve-chart">
          {curve.map((b) => (
            <div className="curve-bar-col" key={b.label}>
              <div
                className="curve-bar"
                style={{ height: `${(b.count / maxCurve) * 100}%` }}
                title={`${b.count} at CMC ${b.label}`}
              />
              <span className="curve-label">{b.label}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="stats-block">
        <h4>Colors</h4>
        {colors.length === 0 && <p className="empty-hint">No cards yet.</p>}
        {colors.map((c) => (
          <div className="color-row" key={c.label}>
            <span className="color-swatch" style={{ background: c.color }} />
            <span className="color-label">{c.label}</span>
            <div className="color-bar-track">
              <div
                className="color-bar-fill"
                style={{ width: `${(c.count / totalColor) * 100}%`, background: c.color }}
              />
            </div>
            <span className="color-count">{c.count}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
