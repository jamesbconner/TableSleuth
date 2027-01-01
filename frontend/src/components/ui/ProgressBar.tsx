import clsx from 'clsx'

const TONES = {
  neutral: 'bg-gray-400',
  ocean: 'bg-[var(--color-ocean-500)]',
  seafoam: 'bg-[var(--color-seafoam-500)]',
  ember: 'bg-[var(--color-ember-500)]',
}

export type ProgressTone = keyof typeof TONES

interface Props {
  label: string
  value: number
  max: number
  tone: ProgressTone
}

/** A bar, with a `<progress>` element for screen readers. Shows nothing while the end is unknown. */
export function ProgressBar({ label, value, max, tone }: Props) {
  if (max <= 0) return null
  return (
    <>
      <progress aria-label={label} value={value} max={max} className="sr-only" />
      <div aria-hidden className="mt-2 h-1.5 rounded-full bg-gray-200 dark:bg-gray-800">
        <div
          className={clsx('h-full rounded-full transition-[width] duration-300', TONES[tone])}
          style={{ width: `${(100 * value) / max}%` }}
        />
      </div>
    </>
  )
}
