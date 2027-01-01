import type { ReactNode } from 'react'
import { Dot, type State } from '@/components/ui/Dot'

interface Props {
  name: string
  detail?: string
  state: State
  text: string
  children?: ReactNode
}

/** One line of a status list: what was checked, and how it is. */
export function StatusRow({ name, detail, state, text, children }: Props) {
  return (
    <div className="px-4 py-3 text-sm grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1">
      <dt className="min-w-0 break-words text-gray-700 dark:text-gray-300">
        {name} {detail && <span className="ml-1 text-gray-500 dark:text-gray-400">{detail}</span>}
      </dt>
      <dd className="flex items-center gap-2 font-medium text-gray-900 dark:text-gray-100">
        <Dot state={state} />
        {text}
      </dd>
      {children && <dd className="col-span-2 min-w-0">{children}</dd>}
    </div>
  )
}
