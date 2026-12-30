import type { Catalog } from '@/api/types'

export const CATALOG_KINDS: Record<Catalog['kind'], string> = {
  glue: 'AWS Glue',
  s3tables: 'S3 Tables',
  rest: 'REST',
  sqlite: 'SQLite file',
  unsupported: 'Not supported',
}
