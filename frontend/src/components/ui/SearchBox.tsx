import { useEffect, useState } from 'react'
import { Input } from './Input'

interface Props {
  label: string
  placeholder: string
  className?: string
  /** The text that is searched for now. */
  value: string
  onChange: (text: string) => void
}

/** A text to search for on the server. Waits for a pause in typing. */
export function SearchBox({ label, placeholder, className, value, onChange }: Props) {
  const [text, setText] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => text !== value && onChange(text), 300)
    return () => clearTimeout(timer)
    // Only typing starts it: the value also changes for other reasons.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])
  return (
    <Input
      type="search"
      aria-label={label}
      placeholder={placeholder}
      className={className}
      maxLength={500}
      value={text}
      onChange={(event) => setText(event.target.value)}
    />
  )
}
