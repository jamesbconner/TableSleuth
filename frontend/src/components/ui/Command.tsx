import { useState } from 'react'
import { Button } from './Button'

interface Props {
  text: string
  /** What runs it. */
  engine?: string
}

/** A command, with a way to copy it. */
export function Command({ text, engine = 'Spark' }: Props) {
  const [state, setState] = useState<'copied' | 'failed' | null>(null)

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setState('copied')
    } catch {
      // Browsers only allow it on a secure address.
      setState('failed')
    }
  }

  return (
    <div className="mt-2">
      <pre className="rounded bg-gray-100 px-3 py-2 font-mono text-xs break-all whitespace-pre-wrap text-gray-900 dark:bg-gray-800 dark:text-gray-100">
        {text}
      </pre>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-gray-600 dark:text-gray-400">
        <Button variant="quiet" onClick={() => void copy()}>
          Copy for {engine}
        </Button>
        <span role="status">
          {state === 'copied' && 'Copied'}
          {state === 'failed' && 'The browser did not allow it. Select the text instead'}
        </span>
      </div>
    </div>
  )
}
