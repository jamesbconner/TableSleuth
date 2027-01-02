import { useState } from 'react'
import type { TableColumn } from '@/api/types'
import { Input } from '@/components/ui/Input'
import { formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const MONO = 'font-mono text-xs break-all text-gray-900 dark:text-gray-100'

/** The columns of a table with their types, and a filter for them. */
export function Columns({ columns }: { columns: TableColumn[] }) {
  const [text, setText] = useState('')
  const wanted = text.trim().toLowerCase()
  const found = columns.filter((each) =>
    [each.path, each.type, each.comment].some((part) => part?.toLowerCase().includes(wanted)),
  )
  // Delta only has them with column mapping.
  const withIds = columns.some((each) => each.id !== null)
  return (
    <>
      <Input
        type="search"
        aria-label="Filter columns"
        placeholder="Filter by name, type or comment"
        className="mt-3 w-full sm:w-80"
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <p className={`mt-3 ${NOTE}`} role="status">
        {wanted
          ? `${formatCount(found.length)} of ${formatCount(columns.length)} match`
          : `${formatCount(columns.length)} ${columns.length === 1 ? 'column' : 'columns'}, with those inside others`}
      </p>
      {found.length > 0 && (
        <table className="card mt-3 w-full text-sm text-gray-700 dark:text-gray-300">
          <thead className="border-b text-left text-xs text-gray-600 dark:text-gray-400">
            <tr>
              <th className="px-4 py-2 font-medium">Column</th>
              <th className="px-4 py-2 font-medium">Type</th>
              {withIds && <th className="px-4 py-2 text-right font-medium">Field id</th>}
            </tr>
          </thead>
          <tbody className="divide-y">
            {found.map((each) => (
              <tr key={each.path}>
                <th scope="row" className="px-4 py-2.5 text-left align-top font-normal">
                  <span className={MONO}>{each.path}</span>
                  {each.comment && (
                    <span className="block text-xs break-words text-gray-600 dark:text-gray-400">
                      {each.comment}
                    </span>
                  )}
                </th>
                <td className="px-4 py-2.5 align-top">
                  <span className="font-mono text-xs break-words">{each.type}</span>
                  {each.required && (
                    <span className="block text-xs text-gray-600 dark:text-gray-400">required</span>
                  )}
                  {each.default !== null && (
                    <span className="block text-xs break-words text-gray-600 dark:text-gray-400">
                      default {each.default || 'empty text'}
                    </span>
                  )}
                </td>
                {withIds && (
                  <td className="px-4 py-2.5 text-right align-top tabular-nums">{each.id}</td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
