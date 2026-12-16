// Class names for the shared look (src/index.css holds the colour tokens). Plain strings, so a
// Link, a button or a label can all take them.

type ButtonVariant = 'primary' | 'accent' | 'secondary' | 'ghost' | 'danger'

const BUTTON: Record<ButtonVariant, string> = {
  // Near-black pill: the main action of a screen or card.
  primary: 'bg-ink text-canvas',
  accent: 'bg-accent text-on-accent',
  secondary: 'border border-line bg-surface text-ink',
  ghost: 'text-ink',
  danger: 'border border-danger/40 text-danger',
}

/** A pill button, at least 48 px high (44 px with `small`). */
export function button(variant: ButtonVariant = 'primary', { small = false } = {}): string {
  const size = small ? 'min-h-11 px-4 text-sm' : 'min-h-12 px-5'
  return `inline-flex items-center justify-center gap-2 rounded-full font-semibold transition active:scale-[0.98] disabled:opacity-40 disabled:active:scale-100 ${size} ${BUTTON[variant]}`
}

/** A white floating card with large rounded corners. */
export const card = 'rounded-3xl bg-surface shadow-card'

/** A text field, select or textarea. */
export const field =
  'min-h-12 w-full rounded-2xl border border-line bg-surface px-4 text-base text-ink placeholder:text-muted focus:border-accent focus:outline-none'

/** A small pill label (project, priority, status). */
export const pill = 'inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium'

/** A tappable pill (hint chips, starter prompts, filters). */
export const chip =
  'inline-flex min-h-11 shrink-0 items-center gap-2 rounded-full border border-line bg-surface px-4 text-sm text-ink transition active:scale-[0.98]'

/** Section headings inside a screen. */
export const sectionTitle = 'text-xs font-semibold tracking-wide text-muted uppercase'
