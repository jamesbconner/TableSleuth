import type { TableFormat } from '@/api/types'

/** What people call the formats of tables. */
export const FORMATS: Record<TableFormat, string> = { iceberg: 'Iceberg', delta: 'Delta' }
