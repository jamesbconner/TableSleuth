import type { TableSource } from '@/api/types'

/** Where a table comes from, in a few words. */
export function sourceLabel(source: TableSource): string {
  if (source.kind === 'catalog') return source.catalog
  return /^s3[an]?:/i.test(source.path) ? 'S3 path' : 'Local path'
}

/** The full address of a table. */
export function sourceAddress(source: TableSource): string {
  if (source.kind === 'path') return source.path
  return [source.catalog, ...source.namespace, source.table].join(' / ')
}
