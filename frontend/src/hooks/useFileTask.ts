import type { Task } from '@/api/types'
import type { Owner } from '@/utils/parquetLink'
import { useLiveTasks, useTasks } from './useTasks'

/** Names a Parquet file and how it is read, for the API. */
export function fileQuery(path: string, { catalog, table }: Owner): URLSearchParams {
  const query = new URLSearchParams({ path })
  if (catalog) query.set('catalog', catalog)
  if (table) query.set('table', table)
  return query
}

/** The newest task of a type for a Parquet file. */
export function useFileTask(
  wanted: string,
  path: string,
  { catalog, table }: Owner,
): Task | undefined {
  const { live } = useLiveTasks()
  const { data: tasks } = useTasks(live)
  return tasks?.find(
    ({ task_type: type, table_id: tableId, arguments: given }) =>
      type === wanted &&
      given.path === path &&
      (given.catalog ?? '') === (catalog ?? '') &&
      `${tableId ?? ''}` === (table ?? ''),
  )
}
