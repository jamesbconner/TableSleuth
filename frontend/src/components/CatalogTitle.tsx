import type { Catalog } from '@/api/types'
import { Labeled } from '@/components/ui/Labeled'
import { CATALOG_KINDS } from '@/utils/catalogKinds'

/** Which catalog a line is about, and what type it has. */
export function CatalogTitle({ name, kind }: Catalog) {
  return (
    <span className="flex flex-wrap gap-x-6 gap-y-1">
      <Labeled label="Catalog">{name}</Labeled>{' '}
      <Labeled label="Type">{CATALOG_KINDS[kind]}</Labeled>
    </span>
  )
}
