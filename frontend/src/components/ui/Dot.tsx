import clsx from 'clsx'

export type State = 'checking' | 'ok' | 'failed' | 'off'

const COLORS: Record<State, string> = {
  checking: 'bg-gray-400',
  ok: 'bg-[var(--color-seafoam-500)]',
  failed: 'bg-[var(--color-ember-500)]',
  off: 'bg-gray-400',
}

/** Whether something works, next to a text that says the same. */
export function Dot({ state }: { state: State }) {
  return (
    <span
      aria-hidden
      className={clsx('inline-block h-2 w-2 shrink-0 rounded-full', COLORS[state])}
    />
  )
}
