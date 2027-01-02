import clsx from 'clsx'
import { useState, type MouseEvent } from 'react'
import type { ParquetFile } from '@/api/types'
import {
  drawColumns,
  drawParts,
  NARROWEST,
  partAt,
  partText,
  sumParts,
  type Drawn,
} from '@/utils/fileMap'
import { formatBytes, formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const NUMBER = 'px-4 py-2 text-right whitespace-nowrap tabular-nums'

const COLORS: Record<Drawn['kind'], string> = {
  header: 'bg-gray-500',
  'row group': 'bg-[var(--color-ocean-600)]',
  'bloom filters': 'bg-[var(--color-ocean-300)]',
  'page indexes': 'bg-[var(--color-ocean-300)]',
  footer: 'bg-gray-500',
  other: 'bg-gray-300 dark:bg-gray-700',
}

interface BarProps {
  /** What the bar shows, for a screen reader. The same numbers are in a table as well. */
  label: string
  parts: Drawn[]
  from: number
  to: number
  /** The row group that is not dimmed. Empty when none is chosen. */
  chosen?: string
  onPoint: (part: Drawn | undefined) => void
  onChoose?: (part: Drawn) => void
}

function Bar({ label, parts, from, to, chosen = '', onPoint, onChoose }: BarProps) {
  const pointedAt = (event: MouseEvent) => {
    const { left, width } = event.currentTarget.getBoundingClientRect()
    return partAt(parts, from, to, event.clientX - left, width)
  }
  const percent = (bytes: number) => `${(100 * bytes) / (to - from)}%`
  return (
    <div
      role="img"
      aria-label={label}
      className={clsx(
        'relative mt-2 h-8 overflow-hidden rounded bg-gray-100 dark:bg-gray-800',
        onChoose && 'cursor-pointer',
      )}
      onMouseMove={(event) => onPoint(pointedAt(event))}
      onMouseLeave={() => onPoint(undefined)}
      // The row group can also be chosen from a list, which a keyboard reaches.
      onClick={(event) => {
        const part = pointedAt(event)
        onPoint(part)
        if (part) onChoose?.(part)
      }}
    >
      {parts.map((part) => (
        <span
          key={part.start}
          className={clsx(
            'absolute inset-y-0 border-r border-white dark:border-gray-900',
            COLORS[part.kind],
            chosen !== '' && part.group !== null && `${part.group}` !== chosen && 'opacity-40',
          )}
          style={{
            left: percent(part.start - from),
            width: percent(part.bytes),
            minWidth: NARROWEST,
          }}
        />
      ))}
    </div>
  )
}

interface Props {
  file: ParquetFile
  parts: NonNullable<ParquetFile['parts']>
  /** The number of a row group, or empty for all of them. */
  group: string
  onChooseGroup: (group: string) => void
}

/** Draws the file with each part where it really is, and the columns of one row group. */
export function FileMap({ file, parts, group, onChooseGroup }: Props) {
  const [pointed, setPointed] = useState<Drawn>()
  const many = file.row_groups.length > 1
  const columns = drawColumns(file)
  const sums = sumParts(parts)
  return (
    <section className="mt-6" aria-labelledby="file-map">
      <h2 id="file-map" className="text-sm font-medium text-gray-900 dark:text-gray-100">
        Inside the file
      </h2>
      <div className="card mt-3 p-4">
        <p className="text-xs text-gray-600 dark:text-gray-400">
          The whole file, {formatBytes(file.bytes)}
        </p>
        <Bar
          label="The parts of the file at their places"
          parts={drawParts(parts)}
          from={0}
          to={file.bytes}
          chosen={group}
          onPoint={setPointed}
          onChoose={
            many ? ({ group: number }) => number !== null && onChooseGroup(`${number}`) : undefined
          }
        />
        {columns.length > 0 && (
          <>
            <p className="mt-4 text-xs text-gray-600 dark:text-gray-400">
              The columns of row group {formatCount(Number(group) + 1)}
            </p>
            <Bar
              label={`The columns of row group ${Number(group) + 1} at their places`}
              parts={columns}
              from={Math.min(...columns.map(({ start }) => start))}
              to={Math.max(...columns.map(({ start, bytes }) => start + bytes))}
              onPoint={setPointed}
            />
          </>
        )}
        <p className={`mt-3 break-all ${NOTE}`}>
          {pointed
            ? partText(pointed)
            : `Point at a part to see what it is.${many ? ' Click a row group to see its columns.' : ''}`}
        </p>
      </div>
      <table className="card mt-3 w-full text-sm text-gray-700 dark:text-gray-300">
        <thead className="border-b text-xs text-gray-600 dark:text-gray-400">
          <tr>
            <th className="px-4 py-2 text-left font-medium">Part</th>
            <th className="px-4 py-2 text-right font-medium">Size</th>
            <th className="px-4 py-2 text-right font-medium">Of the file</th>
            <th className="hidden px-4 py-2 text-right font-medium sm:table-cell">From byte</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {sums.map(({ kind, name, start, bytes }) => (
            <tr key={kind}>
              <th scope="row" className="px-4 py-2 text-left font-normal">
                <span
                  aria-hidden
                  className={`mr-2 inline-block h-2.5 w-2.5 rounded-sm ${COLORS[kind]}`}
                />
                {name}
              </th>
              <td className={NUMBER}>{formatBytes(bytes)}</td>
              <td className={NUMBER}>{((100 * bytes) / file.bytes).toFixed(1)}%</td>
              <td className={`${NUMBER} hidden sm:table-cell`}>{formatCount(start)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
