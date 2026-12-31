import { useRef } from 'react'
import { flushSync } from 'react-dom'

/**
 * Puts the keyboard back on a button after the question that it opened is gone. Without this it would
 * start at the top of the page again.
 */
export function useReturnFocus() {
  const button = useRef<HTMLButtonElement>(null)
  function close(change: () => void) {
    // At once, because the button can be gone while the question is there.
    flushSync(change)
    button.current?.focus()
  }
  return { button, close }
}
