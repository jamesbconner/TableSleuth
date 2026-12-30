/** The page that shows a place in a catalog, where its tables can be added. */
export function catalogLink(catalog: string, namespace: string[] = []): string {
  const pairs = [['catalog', catalog], ...namespace.map((part) => ['namespace', part])]
  return `/tables/add?${new URLSearchParams(pairs)}`
}
