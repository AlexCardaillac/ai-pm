import { chip } from '../../ui/styles.ts'

/** A starter prompt on the new-chat screen: sent at once, or put in the box to finish. */
interface Starter {
  label: string
  text: string
  /** Use the planning model, as the Plan toggle does. */
  plan: boolean
  /** Put the text in the message box instead of sending it (it needs finishing). */
  fill?: boolean
}

const STARTERS: readonly Starter[] = [
  { label: 'Plan my day', text: 'Plan my day', plan: true },
  { label: 'What should I do first?', text: 'What should I do first today?', plan: false },
  { label: "What's blocked?", text: "What's blocked, and what is it waiting on?", plan: false },
  { label: 'Find two hours for…', text: 'Find two hours this week for ', plan: false, fill: true },
]

/** The empty new-chat screen: a big question and the starter chips. */
export function Starters({
  disabled,
  onSend,
  onFill,
}: {
  disabled: boolean
  onSend: (text: string, plan: boolean) => void
  onFill: (text: string) => void
}) {
  return (
    <section aria-labelledby="starters-heading" className="flex flex-col gap-6 py-6">
      <h2 id="starters-heading" className="font-display text-4xl leading-tight font-normal">
        What shall we work on?
      </h2>
      <ul className="flex flex-wrap gap-2" aria-label="Starter prompts">
        {STARTERS.map((starter) => (
          <li key={starter.label}>
            <button
              type="button"
              disabled={disabled}
              onClick={() => (starter.fill ? onFill(starter.text) : onSend(starter.text, starter.plan))}
              className={`${chip} disabled:opacity-40 ${starter.plan ? 'border-accent/40 bg-accent-soft' : ''}`}
            >
              {starter.label}
            </button>
          </li>
        ))}
      </ul>
      <p className="text-sm text-muted">
        Or ask anything about your tasks. Turn on Plan for planning questions: it uses the stronger
        model.
      </p>
    </section>
  )
}
