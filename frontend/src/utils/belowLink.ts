/** The page that shows the tables found in a folder, or one of them, to add it. */
export function belowLink(under: string, path?: string): string {
  return `/tables/add?${new URLSearchParams({ under, ...(path !== undefined && { path }) })}`
}
