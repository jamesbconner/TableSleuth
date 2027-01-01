/** Whose settings a file is read with. A table's come before a catalog's. */
export interface Owner {
  catalog?: string
  table?: string
}

interface Way {
  /** Shows a folder with what is directly in it, instead of all files further down. */
  view?: 'folder'
  /** The folder whose list this file was chosen from. */
  under?: string
}

/** The page that shows a Parquet file or a folder. */
export function parquetLink(path: string, owner: Owner = {}, way: Way = {}): string {
  const given = Object.entries({ path, ...owner, ...way }).filter(([, value]) => value)
  return `/parquet?${new URLSearchParams(given)}`
}

/** The folder that a path is in, or nothing at the top. */
export function parentOf(path: string): string | undefined {
  const parts = /^((?:[a-z][a-z0-9+.-]*:\/{2,3})?.*[^/\\])[/\\][^/\\]+[/\\]*$/i.exec(path)
  return parts && !/^[a-z][a-z0-9+.-]*:$/i.test(parts[1]) ? parts[1] : undefined
}
