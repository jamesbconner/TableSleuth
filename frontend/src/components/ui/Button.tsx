import clsx from 'clsx'
import type { ButtonHTMLAttributes } from 'react'
import { Link, type LinkProps } from 'react-router'

const VARIANTS = {
  primary:
    'bg-[var(--color-ocean-600)] text-white hover:bg-[var(--color-ocean-700)] px-3 py-1.5 text-sm',
  quiet:
    'text-gray-600 hover:bg-gray-100 hover:text-gray-900 dark:text-gray-400 dark:hover:bg-gray-800 dark:hover:text-gray-100 px-2 py-1 text-xs',
}

const BASE = 'rounded font-medium whitespace-nowrap transition-colors disabled:opacity-50'

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: keyof typeof VARIANTS
}

export function Button({ variant = 'primary', className, ...props }: Props) {
  return <button type="button" className={clsx(BASE, VARIANTS[variant], className)} {...props} />
}

/** Looks like a main button, for an action that is a page of its own. */
export function ButtonLink({ className, ...props }: LinkProps) {
  return <Link className={clsx(BASE, VARIANTS.primary, className)} {...props} />
}
