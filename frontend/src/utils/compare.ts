/** The address of a comparison of two versions of a table. */
export function compareAddress(id: number, before: string, after: string): string {
  return `/tables/${id}/compare?before=${before}&after=${after}`
}
