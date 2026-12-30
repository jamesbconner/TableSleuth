import clsx from 'clsx'
import { Link, type LinkProps } from 'react-router'

/** A link to another page of the app, inside text or a list. */
export function TextLink({ className, ...props }: LinkProps) {
  return (
    <Link
      className={clsx(
        'text-[var(--color-ocean-600)] hover:underline dark:text-[var(--color-ocean-300)]',
        className,
      )}
      {...props}
    />
  )
}
