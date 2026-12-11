import type { CurveStats, DeckLine } from '../types'
import { COLOR_META, colorBreakdown } from '../lib/cardStats'

interface Props {
  mainboard: DeckLine[]
  stats: CurveStats | null
}

export default function DeckAnalysis({ mainboard, stats }: Props) {
  const colors = colorBreakdown(mainboard)
  const totalColor = colors.reduce((sum, c) => sum + c.count, 0) || 1

  return (
    <section className="deck-analysis" aria-label="Deck analysis">
      <div className="stats-block">
        <h4>Mana Curve</h4>
        {stats ? (
          <>
            <CurveChart stats={stats} />
            <p className="curve-summary">
              Average <strong>{stats.average_mana_value.toFixed(2)}</strong>, median{' '}
              <strong>{stats.median_mana_value}</strong>, total <strong>{stats.total_mana_value}</strong>.{' '}
              <strong>{stats.lands}</strong> lands.
            </p>
          </>
        ) : (
          <p className="empty-hint">Not available right now.</p>
        )}
      </div>

      {stats && <CurveDetails stats={stats} />}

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
        {stats && <ColorSources colors={stats.colors} />}
      </div>
    </section>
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
  const tags = Object.entries(stats.average_by_tag).sort((a, b) => a[1] - b[1])
  return (
    <>
      <div className="stats-block">
        <h4>Odds, before ramp</h4>
        <StatRows rows={Object.entries(stats.odds).map(([label, p]) => [label, `${Math.round(p * 100)}%`])} />
      </div>
      {tags.length > 0 && (
        <div className="stats-block">
          <h4>Average cost by tag</h4>
          <StatRows rows={tags.map(([tag, value]) => [tag, value.toFixed(1)])} />
        </div>
      )}
    </>
  )
}

function ColorSources({ colors }: { colors: CurveStats['colors'] }) {
  const total = Object.values(colors).reduce((sum, c) => sum + c.symbols, 0)
  const entries = Object.entries(colors)
  if (entries.length < 2) return null
  return (
    <>
      <h5>Mana costs and sources</h5>
      <StatRows
        rows={entries.map(([color, { symbols, sources }]) => [
          COLOR_META[color].label,
          `${Math.round((symbols / total) * 100)}% of costs, ${sources} sources`,
        ])}
      />
    </>
  )
}

function StatRows({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="stat-rows">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}
