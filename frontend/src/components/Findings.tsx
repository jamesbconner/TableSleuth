import { useState, type FormEvent } from 'react'
import type { Finding, LibraryTable } from '@/api/types'
import { LevelBadge } from '@/components/LevelBadge'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Notice } from '@/components/ui/Notice'
import { TextLink } from '@/components/ui/TextLink'
import { useChangeFinding, useFindings } from '@/hooks/useFindings'
import { formatBytes, formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'

type Evidence = Finding['content']['evidence'][number]

function formatEvidence({ value, unit }: Evidence): string {
  if (typeof value === 'string') return value
  switch (unit) {
    case 'bytes':
      return formatBytes(value)
    case 'percent':
      // Rounded down, so that a value never seems to reach a limit that it doesn't.
      return value > 0 && value < 0.01 ? 'Under 1%' : `${Math.floor(value * 100 + 1e-9)}%`
    case 'times':
      return `${formatCount(value)} times`
    default:
      return formatCount(value)
  }
}

function Command({ text }: { text: string }) {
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
          Copy for Spark
        </Button>
        <span role="status">
          {state === 'copied' && 'Copied'}
          {state === 'failed' && 'The browser did not allow it. Select the text instead'}
        </span>
      </div>
    </div>
  )
}

function DismissForm({
  change,
  onDone,
}: {
  change: (note: string) => Promise<unknown>
  onDone: () => void
}) {
  const [note, setNote] = useState('')
  const [pending, setPending] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setPending(true)
    try {
      await change(note)
      onDone()
    } catch {
      // The card shows the error.
      setPending(false)
    }
  }

  return (
    <form className="mt-3 flex flex-wrap gap-2" onSubmit={(event) => void submit(event)}>
      <Input
        autoFocus
        aria-label="Why, if you like"
        placeholder="Why, if you like"
        className="min-w-0 flex-1 basis-56"
        maxLength={1000}
        value={note}
        onChange={(event) => setNote(event.target.value)}
      />
      <Button type="submit" disabled={pending}>
        Dismiss
      </Button>
      <Button variant="quiet" onClick={onDone}>
        Cancel
      </Button>
    </form>
  )
}

function State({ finding }: { finding: Finding }) {
  if (finding.state === 'resolved') return <Badge tone="seafoam">Resolved</Badge>
  if (finding.state === 'dismissed') return <Badge tone="neutral">Dismissed</Badge>
  return <LevelBadge level={finding.level} />
}

function when(finding: Finding): string {
  const since = `Since ${new Date(finding.first_seen_at).toLocaleString()}`
  return finding.resolved_at
    ? `${since}, resolved by ${new Date(finding.resolved_at).toLocaleString()}`
    : since
}

function FindingCard({ finding, tableId }: { finding: Finding; tableId: number }) {
  const [dismissing, setDismissing] = useState(false)
  const change = useChangeFinding(tableId)
  const { content, state } = finding
  const headingId = `finding-${finding.id}`

  return (
    <li>
      <article aria-labelledby={headingId} className="card px-4 py-3">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h3 id={headingId} className={HEADING}>
            {content.title}
          </h3>
          <State finding={finding} />
          <span className="text-xs text-gray-600 dark:text-gray-400">{when(finding)}</span>
          {state === 'open' && !dismissing && (
            <Button variant="quiet" className="ml-auto" onClick={() => setDismissing(true)}>
              Dismiss
            </Button>
          )}
          {state === 'dismissed' && (
            <Button
              variant="quiet"
              className="ml-auto"
              disabled={change.isPending}
              onClick={() => change.mutate({ id: finding.id, dismissed: false })}
            >
              Restore
            </Button>
          )}
        </div>
        {dismissing && (
          <DismissForm
            change={(note) => change.mutateAsync({ id: finding.id, dismissed: true, note })}
            onDone={() => setDismissing(false)}
          />
        )}
        {change.error && (
          <p role="alert" className={ERROR}>
            It could not be changed: {change.error.message}.
          </p>
        )}
        {finding.note && state === 'dismissed' && (
          <p className={`mt-2 break-words ${NOTE}`}>Your note: {finding.note}</p>
        )}
        <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-2">
          {content.evidence.map((each) => (
            <div key={each.label} className="min-w-0">
              <dt className="text-xs text-gray-600 dark:text-gray-400">{each.label}</dt>
              <dd className="text-sm break-words text-gray-900 tabular-nums dark:text-gray-100">
                {formatEvidence(each)}
              </dd>
            </div>
          ))}
        </dl>
        {state !== 'resolved' && (
          <>
            <p className="mt-3 max-w-prose text-sm text-gray-700 dark:text-gray-300">
              {content.why} {content.advice}
            </p>
            {content.command && <Command text={content.command} />}
            <p className="mt-2 max-w-prose text-xs text-gray-600 dark:text-gray-400">
              Limit: {content.limit}.
            </p>
          </>
        )}
      </article>
    </li>
  )
}

function Group({ title, findings, id }: { title: string; findings: Finding[]; id: number }) {
  if (findings.length === 0) return null
  return (
    <section className="mt-6">
      <h2 className={HEADING}>{title}</h2>
      <ul className="mt-2 space-y-3">
        {findings.map((each) => (
          <FindingCard key={each.id} finding={each} tableId={id} />
        ))}
      </ul>
    </section>
  )
}

/** What is wrong with a table, worst first, and what became of earlier findings. */
export function Findings({ table, inspecting }: { table: LibraryTable; inspecting: boolean }) {
  const { data, error } = useFindings(table.id)
  if (error && !data) {
    return (
      <p role="alert" className={`mt-4 ${NOTE}`}>
        The findings could not be loaded ({error.message}).
      </p>
    )
  }
  if (!data) return <p className={`mt-4 ${NOTE}`}>Loading…</p>
  if (!data.checked_at) {
    return (
      <p className={`mt-4 ${NOTE}`}>
        {inspecting
          ? 'The inspection that is running looks for problems too.'
          : 'No inspection has looked for problems yet. Inspect the table to do so.'}
      </p>
    )
  }
  const inState = (state: Finding['state']) => data.findings.filter((each) => each.state === state)
  const open = inState('open')
  const incomplete = data.unchecked.length > 0

  return (
    <>
      {incomplete && (
        <Notice>
          Not everything could be checked.{' '}
          {data.unchecked.map((each) => `${each.title}: ${each.reason}.`).join(' ')}
        </Notice>
      )}
      <p className={`mt-4 ${NOTE}`}>
        {open.length === 0 && (incomplete ? 'Nothing else was found. ' : 'No open findings. ')}
        Checked {new Date(data.checked_at).toLocaleString()}. TableSleuth never changes a table, so
        you run the commands yourself. They name it as TableSleuth knows it, which can differ from
        its name in your Spark. <TextLink to="/limits">Change the limits</TextLink>
      </p>
      <Group title="Open" findings={open} id={table.id} />
      <Group title="Dismissed" findings={inState('dismissed')} id={table.id} />
      <Group title="Resolved" findings={inState('resolved')} id={table.id} />
    </>
  )
}
