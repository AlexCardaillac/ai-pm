import { Segmented } from '../ui/Segmented.tsx'
import { type Theme, useTheme } from './theme.ts'

const OPTIONS: readonly { value: Theme; label: string }[] = [
  { value: 'system', label: 'System' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
]

export function ThemeSettings() {
  const [theme, setTheme] = useTheme()
  return (
    <section className="flex flex-col gap-3">
      <h2 className="font-display text-2xl font-normal">Appearance</h2>
      <Segmented legend="Theme" name="theme" value={theme} options={OPTIONS} onChange={setTheme} />
      <p className="text-sm text-muted">Kept on this device.</p>
    </section>
  )
}
