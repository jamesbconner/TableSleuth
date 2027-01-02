import type { ReactNode } from 'react'
import { Dot, type State } from '@/components/ui/Dot'

interface Props {
  name: ReactNode
  state: State
  text: string
  children?: ReactNode
}

/** One line of a status list: what was checked, and how it is. */
export function StatusRow({ name, state, text, children }: Props) {
  return (
    <div className="px-4 py-3 text-sm flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
      <dt className="min-w-0 break-words text-gray-700 dark:text-gray-300">{name}</dt>
      <dd className="flex min-w-0 items-center gap-2 font-medium text-gray-900 dark:text-gray-100">
        <Dot state={state} />
        {text}
      </dd>
      {children && <dd className="min-w-0 basis-full">{children}</dd>}
    </div>
  )
}
