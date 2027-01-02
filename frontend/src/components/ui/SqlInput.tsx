import clsx from 'clsx'
import type { ComponentProps } from 'react'

interface Props extends Omit<ComponentProps<'textarea'>, 'onChange'> {
  value: string
  onChange: (value: string) => void
}

/** A field for a query, in a form. Ctrl+Enter submits the form. */
export function SqlInput({ className, onChange, ...props }: Props) {
  return (
    <textarea
      className={clsx(
        'block w-full rounded border border-gray-300 bg-white px-3 py-2 font-mono text-sm text-gray-900 placeholder:text-gray-500 dark:border-gray-600 dark:bg-gray-950 dark:text-gray-100 dark:placeholder:text-gray-400',
        className,
      )}
      spellCheck={false}
      onChange={(event) => onChange(event.target.value)}
      onKeyDown={(event) => {
        if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
          event.currentTarget.form?.requestSubmit()
        }
      }}
      {...props}
    />
  )
}
