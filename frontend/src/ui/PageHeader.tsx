import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { Icon } from './Icon.tsx'

type Back = { label: string } & ({ to: string } | { onClick: () => void })

const round =
  'flex size-11 shrink-0 items-center justify-center rounded-full bg-surface text-ink shadow-card active:scale-95'

/** A round back button: a link, or a button for "go back in history". */
export function BackButton({ back }: { back: Back }) {
  return 'to' in back ? (
    <Link to={back.to} aria-label={back.label} className={round}>
      <Icon name="back" className="size-5" />
    </Link>
  ) : (
    <button type="button" aria-label={back.label} onClick={back.onClick} className={round}>
      <Icon name="back" className="size-5" />
    </button>
  )
}

/**
 * A screen's title in the display serif, with an optional line above it (a date, a greeting),
 * a back button and an action on the right.
 */
export function PageHeader({
  title,
  eyebrow,
  back,
  action,
  compact = false,
}: {
  title: ReactNode
  eyebrow?: ReactNode
  back?: Back
  action?: ReactNode
  /** A smaller title, for screens whose title is long (a chat, a project). */
  compact?: boolean
}) {
  return (
    <header className="flex flex-col gap-3 pt-2">
      {(back || (action && compact)) && (
        <div className="flex items-center justify-between gap-3">
          {back ? <BackButton back={back} /> : <span />}
          {compact && action}
        </div>
      )}
      <div className="flex items-end justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          {eyebrow && <p className="text-sm text-muted">{eyebrow}</p>}
          <h1
            className={`font-display leading-none font-normal tracking-tight break-words ${compact ? 'text-3xl' : 'text-5xl'}`}
          >
            {title}
          </h1>
        </div>
        {!compact && action}
      </div>
    </header>
  )
}
