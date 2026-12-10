import type { Availability, AvailabilityStatus } from '../types'

const ICONS: Record<AvailabilityStatus, { label: string; help: string; path: string }> = {
  owned: { label: 'Owned', help: 'You have a free copy', path: 'M3 8.5 6.5 12 13 4.5' },
  in_use: {
    label: 'In another deck',
    help: 'Your copy is in another built deck',
    path: 'M5.5 5.5v-3h8v8h-3M2.5 5.5h8v8h-8z',
  },
  ordered: {
    label: 'On order',
    help: "You ordered it and it hasn't arrived yet",
    path: 'M2.5 4h11v8h-11zM2.5 4.5 8 9l5.5-4.5',
  },
  friend: {
    label: 'A friend has it',
    help: 'You could borrow it from a friend',
    path: 'M8 8a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM3 14c0-5 10-5 10 0',
  },
  buy: {
    label: 'Need to buy',
    help: 'Neither you nor a friend has a spare copy',
    path: 'M1.5 2.5h2l1.5 8h7l1.5-5.5H4M6 13.5h.01M11.5 13.5h.01',
  },
}

function Icon({ status }: { status: AvailabilityStatus }) {
  return (
    <svg className={`availability-icon availability-${status}`} viewBox="0 0 16 16" aria-hidden="true">
      <path d={ICONS[status].path} />
    </svg>
  )
}

export default function AvailabilityIcon({ availability }: { availability?: Availability }) {
  if (!availability) return <span className="availability" />
  const { status, detail } = availability
  const tip = `${ICONS[status].label}: ${detail}`
  return (
    <span className="availability" role="img" aria-label={tip} data-tip={tip}>
      <Icon status={status} />
    </span>
  )
}

export function AvailabilityLegend() {
  return (
    <ul className="availability-legend">
      {(Object.keys(ICONS) as AvailabilityStatus[]).map((status) => (
        <li key={status} data-tip={ICONS[status].help}>
          <Icon status={status} /> {ICONS[status].label}
        </li>
      ))}
    </ul>
  )
}
