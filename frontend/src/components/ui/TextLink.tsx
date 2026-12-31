import clsx from 'clsx'
import { Link, type LinkProps } from 'react-router'

/** A link to another page of the app. Underlined in text, where only the color would show it. */
export function TextLink({ className, ...props }: LinkProps) {
  return (
    <Link
      className={clsx(
        'text-[var(--color-ocean-600)] hover:underline [p_&]:underline dark:text-[var(--color-ocean-300)]',
        className,
      )}
      {...props}
    />
  )
}
