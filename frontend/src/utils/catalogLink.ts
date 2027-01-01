/** The page that shows a place in a catalog, or one of the tables there, to add it. */
export function catalogLink(catalog: string, namespace: string[] = [], table?: string): string {
  const pairs = [['catalog', catalog], ...namespace.map((part) => ['namespace', part])]
  if (table !== undefined) pairs.push(['table', table])
  return `/tables/add?${new URLSearchParams(pairs)}`
}
