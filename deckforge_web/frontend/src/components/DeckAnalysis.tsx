import type { CurveStats, DeckLine, LandOdds } from '../types'
import { COLOR_META, colorBreakdown, costByTagGroup } from '../lib/cardStats'

interface Props {
  mainboard: DeckLine[]
  stats: CurveStats | null
  tagGroups: Readonly<Record<string, readonly string[]>>
}

export default function DeckAnalysis({ mainboard, stats, tagGroups }: Props) {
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
              <strong>{stats.median_mana_value}</strong>, total <strong>{stats.total_mana_value}</strong>.
            </p>
          </>
        ) : (
          <p className="empty-hint">Not available right now.</p>
        )}
      </div>

      {stats && <CurveDetails stats={stats} tagGroups={tagGroups} />}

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

function percent({ lands_only, with_modal }: LandOdds): string {
  const [low, high] = [lands_only, with_modal].map((p) => Math.round(p * 100)).sort((a, b) => a - b)
  return low === high ? `${low}%` : `${low}–${high}%`
}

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
            data-tip={`${b.label} mana: ${b.permanents} permanents, ${b.spells} spells${
              b.on_curve ? `. ${percent(b.on_curve)} to have the lands on turn ${parseInt(b.label)}` : ''
            }`}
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

function CurveDetails({ stats, tagGroups }: { stats: CurveStats; tagGroups: Props['tagGroups'] }) {
  const modal = stats.modal_lands
  const later = stats.becomes_land
  const { always, sometimes } = stats.tapped_lands
  const tagCosts = costByTagGroup(stats.average_by_tag, stats.average_by_tag_group, tagGroups)
  return (
    <>
      <div className="stats-block">
        <h4>Lands</h4>
        <p className="land-counts">
          <strong>{stats.lands}</strong> lands
          {modal.length > 0 && (
            <span className="has-tip" data-tip={modal.join(', ')}>
              {' '}
              + <strong>{modal.length}</strong> {modal.length === 1 ? 'card' : 'cards'} that can be
              {modal.length === 1 ? ' a land' : ' lands'}
            </span>
          )}
        </p>
        {later.length > 0 && (
          <p className="land-counts">
            <span className="has-tip" data-tip={`${later.join(', ')}. Not counted in the odds below`}>
              <strong>{later.length}</strong> more can become {later.length === 1 ? 'a land' : 'lands'} later
            </span>
          </p>
        )}
        {always.length + sometimes.length > 0 && (
          <p className="land-counts">
            Enter tapped:{' '}
            <span className="has-tip" data-tip={always.join(', ') || 'None'}>
              <strong>{always.length}</strong> always
            </span>
            ,{' '}
            <span className="has-tip" data-tip={sometimes.join(', ') || 'None'}>
              <strong>{sometimes.length}</strong> sometimes
            </span>
          </p>
        )}
        <h5>Odds from lands alone</h5>
        <StatRows rows={stats.odds.map((o) => [o.label, percent(o)])} />
        {modal.length > 0 && (
          <p className="land-note">Ranges run from lands only to also playing those cards as lands.</p>
        )}
      </div>
      {tagCosts.length > 0 && (
        <div className="stats-block">
          <h4>Average cost by tag</h4>
          {tagCosts.map((section) => (
            <div className="tag-cost-section" key={section.group ?? ''}>
              {section.group && (
                <h5 className="tag-cost-group">
                  {section.group} <span>{section.average?.toFixed(1)}</span>
                </h5>
              )}
              <StatRows rows={section.tags.map(([tag, value]) => [tag, value.toFixed(1)])} />
            </div>
          ))}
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
