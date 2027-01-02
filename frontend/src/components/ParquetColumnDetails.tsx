import type { ReactNode } from 'react'
import type { ParquetColumn } from '@/api/types'
import { formatCount } from '@/utils/format'

const SMALL = 'text-xs text-gray-600 dark:text-gray-400'

function Entry({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className={SMALL}>{name}</dt>
      <dd className="text-gray-900 tabular-nums dark:text-gray-100">{children}</dd>
    </div>
  )
}

function count(number: number, one: string, many: string): string {
  return `${number} ${number === 1 ? one : many}`
}

/** How a column can have nulls and lists, and what the numbers for that mean. */
function Levels({ column }: { column: ParquetColumn }) {
  const { definition_level: definition, repetition_level: repetition } = column
  const optional = definition - repetition
  const lists = count(repetition, 'list or map', 'lists or maps')
  return (
    <>
      <Entry name="Can have nulls">
        {optional > 0 ? 'Yes' : repetition > 0 ? 'No, but a list can be empty' : 'No'}
      </Entry>
      <Entry name="Definition levels">
        {definition === 0 ? 'None' : `Up to ${definition}`}
        <p className={SMALL}>
          {definition === 0
            ? 'Every row has a value, so nothing has to say which ones are there.'
            : `They say which values are there. In its path, ${count(optional, 'part', 'parts')} can be null${repetition > 0 ? `, and ${lists} can be empty` : ''}.`}
        </p>
      </Entry>
      <Entry name="Repetition levels">
        {repetition === 0 ? 'None' : `Up to ${repetition}`}
        <p className={SMALL}>
          {repetition === 0
            ? 'It is not inside a list, so each row has one value.'
            : `They say where a new list starts. It is inside ${lists}.`}
        </p>
      </Entry>
    </>
  )
}

const PLACES = [
  ['dictionary', 'Dictionary'],
  ['data', 'Data'],
  ['column_index', 'Page index, values'],
  ['offset_index', 'Page index, places'],
  ['bloom_filter', 'Bloom filter'],
] as const

/** More about a column than fits in its row. */
export function ParquetColumnDetails({ column }: { column: ParquetColumn }) {
  const { places } = column
  return (
    <>
      <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
        <Levels column={column} />
        {places &&
          PLACES.map(([name, label]) => (
            <Entry key={name} name={`${label} from byte`}>
              {places[name] === null ? 'None' : formatCount(places[name])}
            </Entry>
          ))}
      </dl>
      {!places && (
        <p className={`mt-3 ${SMALL}`}>
          Choose a single row group to see where its dictionary, data and indexes start. It can’t be
          told for every file.
        </p>
      )}
    </>
  )
}
