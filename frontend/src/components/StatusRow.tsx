import clsx from 'clsx'

export type State = 'checking' | 'ok' | 'failed' | 'off'

const DOTS: Record<State, string> = {
  checking: 'bg-gray-400',
  ok: 'bg-[var(--color-seafoam-500)]',
  failed: 'bg-[var(--color-ember-500)]',
  off: 'bg-gray-400',
}

interface Props {
  name: string
  detail?: string
  state: State
  text: string
}

/** One line of a status list: what was checked, and how it is. */
export function StatusRow({ name, detail, state, text }: Props) {
  return (
    <div className="px-4 py-3 flex items-center justify-between gap-4 text-sm">
      <dt className="min-w-0 break-words text-gray-700 dark:text-gray-300">
        {name}
        {detail && <span className="ml-2 text-gray-500 dark:text-gray-400">{detail}</span>}
      </dt>
      <dd className="flex items-center gap-2 font-medium text-gray-900 dark:text-gray-100">
        <span aria-hidden className={clsx('h-2 w-2 shrink-0 rounded-full', DOTS[state])} />
        {text}
      </dd>
    </div>
  )
}
