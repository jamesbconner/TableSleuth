import { useState, type ReactNode } from 'react'
import type { ColumnProfile } from '@/api/types'
import { Foldout } from '@/components/ui/Foldout'
import { formatCount, formatRange } from '@/utils/format'

const SMALL = 'text-xs text-gray-600 dark:text-gray-400'
const HEADING = 'text-xs font-medium text-gray-900 dark:text-gray-100'
const SHORT = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 6 })
const LONG = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
const ESTIMATE = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 4 })

/** Rounds only what is behind the point, because "1,200,000" would look exact. */
function calculated(value: number): string {
  return (Math.abs(value) < 100_000 ? SHORT : LONG).format(value)
}

/** Without digits that an estimate can't know. Other types than these have few or need them all. */
function estimated(value: string, type: string): string {
  return type === 'DOUBLE' || type === 'FLOAT' ? ESTIMATE.format(Number(value)) : value
}

function part(count: number, all: number): string {
  if (all === 0) return ''
  const percent = (count / all) * 100
  if (count > 0 && percent < 0.1) return 'less than 0.1%'
  // Never "100%" when some are left.
  if (count < all && percent > 99.9) return 'more than 99.9%'
  return `${Number(percent.toFixed(1))}%`
}

function Value({ children }: { children: string | null }) {
  if (children === null) return 'None'
  return <span className="font-mono text-xs break-all">{children || 'empty text'}</span>
}

function Line({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-1">
      <dt className="shrink-0 text-gray-600 dark:text-gray-400">{name}</dt>
      <dd className="min-w-0 text-right text-gray-900 tabular-nums dark:text-gray-100">
        {children}
      </dd>
    </div>
  )
}

function Lengths({ profile }: { profile: ColumnProfile }) {
  const { shortest, longest, empty } = profile
  if (shortest === null) return null
  return (
    <>
      <Line name="Length">
        {shortest === longest
          ? formatCount(longest)
          : `${formatCount(shortest)} to ${formatCount(longest)}`}{' '}
        characters
      </Line>
      {!!empty && <Line name="Empty text">{formatCount(empty)}</Line>}
    </>
  )
}

function Numbers({ profile }: { profile: ColumnProfile }) {
  const { type, average, deviation, quartiles, not_finite: notFinite } = profile
  return (
    <>
      {average !== null && <Line name="Average">{calculated(average)}</Line>}
      {deviation !== null && <Line name="Standard deviation">{calculated(deviation)}</Line>}
      {quartiles &&
        ['25% are below', 'Half are below', '75% are below'].map((name, index) => (
          <Line key={name} name={name}>
            about <Value>{estimated(quartiles[index], type)}</Value>
          </Line>
        ))}
      {notFinite > 0 && <Line name="Infinite or not a number">{formatCount(notFinite)}</Line>}
    </>
  )
}

function Facts({ profile }: { profile: ColumnProfile }) {
  const { rows, nulls, distinct, distinct_is_exact: exact, smallest, largest } = profile
  return (
    <dl className="text-sm">
      <Line name="Nulls">
        {formatCount(nulls)}
        {nulls > 0 && ` (${part(nulls, rows)})`}
      </Line>
      {distinct !== null && (
        <Line name="Different values">
          {!exact && 'about '}
          {formatCount(distinct)}
        </Line>
      )}
      {smallest !== null && (
        <>
          <Line name="Smallest">
            <Value>{smallest}</Value>
          </Line>
          <Line name="Largest">
            <Value>{largest}</Value>
          </Line>
        </>
      )}
      <Lengths profile={profile} />
      <Numbers profile={profile} />
    </dl>
  )
}

type Bins = NonNullable<ColumnProfile['bins']>

/** How the values are spread. Each bar covers an equal part of the range. */
function Spread({ name, bins }: { name: string; bins: Bins }) {
  const [chosen, setChosen] = useState<number | null>(null)
  const most = Math.max(...bins.map(({ count }) => count))
  const bin = chosen === null ? null : bins[chosen]
  return (
    <section>
      <h4 className={HEADING}>Spread</h4>
      <div
        aria-hidden
        className="mt-2 flex h-24 items-stretch border-b"
        onMouseLeave={() => setChosen(null)}
      >
        {bins.map(({ count }, index) => (
          // The whole height reacts, because a low bar is hard to hit.
          <div
            key={index}
            className="flex flex-1 items-end px-px hover:bg-gray-100 dark:hover:bg-gray-800"
            onMouseEnter={() => setChosen(index)}
          >
            <div
              className="w-full rounded-t-sm bg-[var(--color-ocean-500)]"
              // Even one value is visible.
              style={{ height: count === 0 ? 0 : `max(2px, ${(count / most) * 100}%)` }}
            />
          </div>
        ))}
      </div>
      <p aria-hidden className={`mt-1 min-h-8 tabular-nums ${SMALL}`}>
        {bin
          ? `${formatRange(bin)}: ${formatCount(bin.count)}`
          : `${bins[0].first} to ${bins[bins.length - 1].last}. Point at a bar for its numbers.`}
      </p>
      {/* A table itself can't be made that small, and would widen the page. */}
      <div className="sr-only">
        <table>
          <caption>Spread of {name}</caption>
          <tbody>
            {bins.map((each, index) => (
              <tr key={index}>
                <th scope="row">{formatRange(each)}</th>
                <td>{formatCount(each.count)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Common({ profile }: { profile: ColumnProfile }) {
  const { top, distinct, rows, nulls } = profile
  if (distinct === null || distinct === 0) return null
  if (top === null) {
    return (
      <p className={SMALL}>There are too many different values to count the most common ones.</p>
    )
  }
  if (top[0].count === 1) return <p className={SMALL}>Every value is there only once.</p>
  return (
    <section>
      <h4 className={HEADING}>
        {distinct > top.length ? `The ${top.length} most common values` : 'All values'}
      </h4>
      <ol className="mt-1 text-sm">
        {top.map(({ value, count }, index) => (
          // Long values are cut, so two can look the same.
          <li key={index} className="flex items-baseline justify-between gap-4 py-0.5">
            <Value>{value}</Value>
            <span className="shrink-0 text-gray-900 tabular-nums dark:text-gray-100">
              {formatCount(count)} <span className={SMALL}>{part(count, rows - nulls)}</span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  )
}

function Content({ profile }: { profile: ColumnProfile }) {
  const { name, distinct, bins } = profile
  return (
    <div className="mt-2 grid gap-x-8 gap-y-4 md:grid-cols-2">
      <Facts profile={profile} />
      <div className="space-y-4">
        {bins && <Spread name={name} bins={bins} />}
        <Common profile={profile} />
        {distinct === null && (
          <p className={SMALL}>Only nulls are counted for columns with others inside.</p>
        )}
      </div>
    </div>
  )
}

const NAME = 'font-mono text-sm break-all text-gray-900 dark:text-gray-100'

/** What is in one column. */
export function ProfileCard({ profile }: { profile: ColumnProfile }) {
  const { name, type, rows } = profile
  return (
    <article aria-label={name} className="card px-4 py-3">
      <h3 className={NAME}>{name}</h3>
      <p className={`break-words ${SMALL}`}>
        {type} · {formatCount(rows)} rows · read {new Date(profile.read_at).toLocaleString()}
      </p>
      <Content profile={profile} />
    </article>
  )
}

function inShort({ type, rows, nulls, distinct, distinct_is_exact: exact }: ColumnProfile): string {
  const found = [type, `${formatCount(rows)} rows`]
  found.push(nulls === 0 ? 'no nulls' : `${formatCount(nulls)} nulls`)
  if (distinct !== null) {
    const values = distinct === 1 ? 'value' : 'different values'
    found.push(`${exact ? '' : 'about '}${formatCount(distinct)} ${values}`)
  }
  return found.join(' · ')
}

/** A column that was profiled earlier: the main numbers, and the rest when it is opened. */
export function FoldedProfile({ profile }: { profile: ColumnProfile }) {
  const { name, read_at: time } = profile
  const summary = (
    <>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <span className={NAME}>{name}</span>
        <time dateTime={time} className={SMALL}>
          {new Date(time).toLocaleString()}
        </time>
      </div>
      <p className={`break-words ${SMALL}`}>{inShort(profile)}</p>
    </>
  )
  return (
    <article aria-label={name}>
      <Foldout summary={summary}>
        <Content profile={profile} />
      </Foldout>
    </article>
  )
}
