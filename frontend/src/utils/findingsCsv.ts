import type { Finding, TableFindings } from '@/api/types'
import { csvOf } from './csv'

const COLUMNS = [
  'Table',
  'Finding',
  'About',
  'State',
  'Level',
  'Evidence',
  'Limit',
  'Why',
  'Advice',
  'Command',
  'Command for Athena',
  'Note',
  'First seen',
  'Last seen',
  'Resolved',
]

type Evidence = Finding['content']['evidence'][number]

/** With exact numbers, where the page rounds them. */
function exact({ label, value, unit }: Evidence): string {
  if (typeof value === 'string') return `${label}: ${value}`
  if (unit === 'percent') return `${label}: ${Number((value * 100).toFixed(4))}%`
  return `${label}: ${value}${unit === 'bytes' || unit === 'times' ? ` ${unit}` : ''}`
}

/** All findings of a table, and what could not be checked, so that nothing seems to be fine. */
export function findingsCsv(table: string, { findings, unchecked }: TableFindings): string {
  const rows = findings.map(({ content, ...finding }) => [
    table,
    content.title,
    finding.subject || null,
    finding.state,
    finding.level,
    content.evidence.map(exact).join('; '),
    content.limit,
    content.why,
    content.advice,
    content.command,
    content.athena?.text ?? null,
    finding.note,
    finding.first_seen_at,
    finding.last_seen_at,
    finding.resolved_at,
  ])
  const missing = unchecked.map(({ title, reason }) => {
    const row: (string | null)[] = COLUMNS.map(() => null)
    row[0] = table
    row[1] = title
    row[3] = 'not checked'
    row[7] = reason
    return row
  })
  return csvOf(COLUMNS, [...rows, ...missing])
}
