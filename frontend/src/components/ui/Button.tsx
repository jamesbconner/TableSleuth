import clsx from 'clsx'
import type { ButtonHTMLAttributes } from 'react'

const VARIANTS = {
  primary:
    'bg-[var(--color-ocean-600)] text-white hover:bg-[var(--color-ocean-700)] px-3 py-1.5 text-sm',
  quiet:
    'text-gray-600 hover:bg-gray-100 hover:text-gray-900 dark:text-gray-400 dark:hover:bg-gray-800 dark:hover:text-gray-100 px-2 py-1 text-xs',
}

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: keyof typeof VARIANTS
}

export function Button({ variant = 'primary', className, ...props }: Props) {
  return (
    <button
      type="button"
      className={clsx(
        'rounded font-medium whitespace-nowrap transition-colors disabled:opacity-50',
        VARIANTS[variant],
        className,
      )}
      {...props}
    />
  )
}
