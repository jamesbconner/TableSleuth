/** Whose settings a file is read with. A table's come before a catalog's. */
export interface Owner {
  catalog?: string
  table?: string
}

/** The page that shows a Parquet file or a folder. */
export function parquetLink(path: string, owner: Owner = {}): string {
  const given = Object.entries({ path, ...owner }).filter(([, value]) => value)
  return `/parquet?${new URLSearchParams(given)}`
}

/** The folder that a path is in, or nothing at the top. */
export function parentOf(path: string): string | undefined {
  const parts = /^((?:[a-z][a-z0-9+.-]*:\/{2,3})?.*[^/\\])[/\\][^/\\]+[/\\]*$/i.exec(path)
  return parts && !/^[a-z][a-z0-9+.-]*:$/i.test(parts[1]) ? parts[1] : undefined
}
