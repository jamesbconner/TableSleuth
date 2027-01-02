import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import type { Finding, LibraryTable } from '@/api/types'
import { FindingContent, FindingHeading } from '@/components/FindingContent'
import { SaveCsv } from '@/components/SaveCsv'
import { Button } from '@/components/ui/Button'
import { Foldout } from '@/components/ui/Foldout'
import { Input } from '@/components/ui/Input'
import { Notice } from '@/components/ui/Notice'
import { TextLink } from '@/components/ui/TextLink'
import { useChangeFinding, useFindings } from '@/hooks/useFindings'
import { useReturnFocus } from '@/hooks/useReturnFocus'
import { findingsCsv } from '@/utils/findingsCsv'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'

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

function ChangeError({ error }: { error: Error | null }) {
  return (
    error && (
      <p role="alert" className={ERROR}>
        It could not be changed: {error.message}.
      </p>
    )
  )
}

interface FindingProps {
  finding: Finding
  tableId: number
  /** Whether the user just moved it here, so the keyboard should follow. */
  moved: boolean
  onMove: () => void
}

/** What both kinds of findings share: the place that gets the keyboard, and the name. */
function FindingArticle({
  finding,
  moved,
  className,
  children,
}: Pick<FindingProps, 'finding' | 'moved'> & { className?: string; children: ReactNode }) {
  const article = useRef<HTMLElement>(null)
  useEffect(() => {
    // Without scrolling, because the group can be far down.
    if (moved) article.current?.focus({ preventScroll: true })
    // Only when the finding appears in its new group.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return (
    <article
      ref={article}
      tabIndex={-1}
      aria-labelledby={`finding-${finding.id}`}
      className={className}
    >
      {children}
    </article>
  )
}

function OpenFinding({ finding, tableId, moved, onMove }: FindingProps) {
  const [dismissing, setDismissing] = useState(false)
  const { button, close } = useReturnFocus()
  const change = useChangeFinding(tableId)
  return (
    <FindingArticle finding={finding} moved={moved} className="card px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <FindingHeading finding={finding} />
        {!dismissing && (
          <Button
            ref={button}
            variant="quiet"
            className="ml-auto"
            onClick={() => setDismissing(true)}
          >
            Dismiss
          </Button>
        )}
      </div>
      {dismissing && (
        <DismissForm
          change={(note) => {
            onMove()
            return change.mutateAsync({ id: finding.id, dismissed: true, note })
          }}
          onDone={() => close(() => setDismissing(false))}
        />
      )}
      <ChangeError error={change.error} />
      <FindingContent finding={finding} />
    </FindingArticle>
  )
}

/** A finding that needs nothing now: a row, and the rest when it is opened. */
function FoldedFinding({ finding, tableId, moved, onMove }: FindingProps) {
  const change = useChangeFinding(tableId)
  const isDismissed = finding.state === 'dismissed'
  const summary = (
    <>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <FindingHeading finding={finding} />
      </div>
      {finding.note && isDismissed && (
        <p className={`break-words ${NOTE}`}>Your note: {finding.note}</p>
      )}
    </>
  )
  return (
    <FindingArticle finding={finding} moved={moved} className="-outline-offset-2">
      <Foldout summary={summary}>
        <FindingContent finding={finding} />
        {isDismissed && (
          <Button
            variant="quiet"
            className="mt-2 -ml-2"
            disabled={change.isPending}
            onClick={() => {
              onMove()
              change.mutate({ id: finding.id, dismissed: false })
            }}
          >
            Restore
          </Button>
        )}
        <ChangeError error={change.error} />
      </Foldout>
    </FindingArticle>
  )
}

interface GroupProps {
  title: string
  findings: Finding[]
  /** Folded ones are rows of one card. */
  folded?: boolean
  id: number
  moved: number | null
  onMove: (finding: number) => void
}

function Group({ title, findings, folded = false, id, moved, onMove }: GroupProps) {
  if (findings.length === 0) return null
  const Item = folded ? FoldedFinding : OpenFinding
  return (
    <section className="mt-6">
      <h2 className={HEADING}>{title}</h2>
      <ul className={folded ? 'card mt-2 divide-y overflow-hidden' : 'mt-2 space-y-3'}>
        {findings.map((each) => (
          <li key={each.id}>
            <Item
              finding={each}
              tableId={id}
              moved={moved === each.id}
              onMove={() => onMove(each.id)}
            />
          </li>
        ))}
      </ul>
    </section>
  )
}

/** What is wrong with a table, worst first, and what became of earlier findings. */
export function Findings({ table, inspecting }: { table: LibraryTable; inspecting: boolean }) {
  const { data, error } = useFindings(table.id)
  const [moved, setMoved] = useState<number | null>(null)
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
  const group = { id: table.id, moved, onMove: setMoved }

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
        its name in your Spark. <TextLink to="/settings">Change the limits</TextLink>
      </p>
      {data.findings.length > 0 && (
        <SaveCsv
          name={`${table.name}-findings`}
          text={() => findingsCsv(table.name, data)}
          className="mt-2 -ml-2"
        />
      )}
      <Group title="Open" findings={open} {...group} />
      <Group title="Dismissed" findings={inState('dismissed')} folded {...group} />
      <Group title="Resolved" findings={inState('resolved')} folded {...group} />
    </>
  )
}
