import type { Card, CurveStats, DeckLine } from '../types'
import { COLOR_META, colorBreakdown } from '../lib/cardStats'
import ManaCost from './ManaCost'

interface Props {
  mainboard: DeckLine[]
  stats: CurveStats | null
  previewCard: Card | null
}

export default function DeckStatsSidebar({ mainboard, stats, previewCard }: Props) {
  const colors = colorBreakdown(mainboard)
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
        {stats ? (
          <>
            <CurveChart stats={stats} />
            <CurveDetails stats={stats} />
          </>
        ) : (
          <p className="empty-hint">Not available right now.</p>
        )}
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

const CURVE_HEIGHT_PX = 76

function CurveChart({ stats }: { stats: CurveStats }) {
  const bars = Object.entries(stats.by_mana_value).map(([label, b]) => ({
    label,
    ...b,
    total: b.permanents + b.spells,
  }))
  const tallest = Math.max(1, ...bars.map((b) => b.total))
  return (
    <>
      <div className="curve-chart">
        {bars.map((b) => (
          <div
            className="curve-bar-col"
            key={b.label}
            data-tip={`${b.label} mana: ${b.permanents} permanents, ${b.spells} spells`}
          >
            <span className="curve-count">{b.total || ''}</span>
            <div className="curve-bar" style={{ height: `${(b.total / tallest) * CURVE_HEIGHT_PX}px` }}>
              <div className="curve-spells" style={{ flexGrow: b.spells }} />
              <div className="curve-permanents" style={{ flexGrow: b.permanents }} />
            </div>
            <span className="curve-label">{b.label}</span>
          </div>
        ))}
      </div>
      <p className="curve-key">
        <span className="curve-permanents" /> Permanents <span className="curve-spells" /> Spells
      </p>
    </>
  )
}

function CurveDetails({ stats }: { stats: CurveStats }) {
  const totalSymbols = Object.values(stats.colors).reduce((sum, c) => sum + c.symbols, 0)
  const tags = Object.entries(stats.average_by_tag).sort((a, b) => a[1] - b[1])
  return (
    <div className="curve-details">
      <p>
        Average <strong>{stats.average_mana_value.toFixed(2)}</strong>, median{' '}
        <strong>{stats.median_mana_value}</strong>, total <strong>{stats.total_mana_value}</strong>.{' '}
        <strong>{stats.lands}</strong> lands.
      </p>
      <h5>Odds, before ramp</h5>
      <StatRows rows={Object.entries(stats.odds).map(([label, p]) => [label, `${Math.round(p * 100)}%`])} />
      {Object.keys(stats.colors).length > 1 && (
        <>
          <h5>Share of mana costs and sources</h5>
          <StatRows
            rows={Object.entries(stats.colors).map(([color, { symbols, sources }]) => [
              COLOR_META[color].label,
              `${Math.round((symbols / totalSymbols) * 100)}% of costs, ${sources} sources`,
            ])}
          />
        </>
      )}
      {tags.length > 0 && (
        <details>
          <summary>Average cost by tag</summary>
          <StatRows rows={tags.map(([tag, value]) => [tag, value.toFixed(1)])} />
        </details>
      )}
    </div>
  )
}

function StatRows({ rows }: { rows: [string, string][] }) {
  return (
    <dl>
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}
