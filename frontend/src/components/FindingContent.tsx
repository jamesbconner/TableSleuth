import type { Finding } from '@/api/types'
import { LevelBadge } from '@/components/LevelBadge'
import { Badge } from '@/components/ui/Badge'
import { Command } from '@/components/ui/Command'
import { formatBytes, formatCount } from '@/utils/format'

const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'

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

/** What was found, how bad it is, and since when. */
export function FindingHeading({ finding }: { finding: Finding }) {
  return (
    <>
      <h3 id={`finding-${finding.id}`} className={HEADING}>
        {finding.content.title}
      </h3>
      <State finding={finding} />
      <span className="text-xs text-gray-600 dark:text-gray-400">{when(finding)}</span>
    </>
  )
}

/** The numbers behind a finding, and what to do about it. */
export function FindingContent({ finding: { content, state } }: { finding: Finding }) {
  return (
    <>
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
          {content.athena && (
            <>
              <Command text={content.athena.text} engine="Athena" />
              <p className="mt-1 max-w-prose text-sm text-gray-700 dark:text-gray-300">
                {content.athena.note}
              </p>
            </>
          )}
          <p className="mt-2 max-w-prose text-xs text-gray-600 dark:text-gray-400">
            Limit: {content.limit}.
          </p>
        </>
      )}
    </>
  )
}
