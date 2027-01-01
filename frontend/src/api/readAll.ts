/**
 * Reads a list that the server gives in pages, all of it. Fails when the list changes meanwhile,
 * because then some of it could be missing or there twice.
 */
export async function readAll<Page extends { total: number }, Item>(
  getPage: (offset: number) => Promise<Page>,
  itemsOf: (page: Page) => Item[],
): Promise<Item[]> {
  let page = await getPage(0)
  const { total } = page
  let found = itemsOf(page)
  while (found.length < total) {
    page = await getPage(found.length)
    const more = itemsOf(page)
    if (page.total !== total || more.length === 0) {
      throw new Error('The list changed while it was read. Try again')
    }
    found = found.concat(more)
  }
  return found
}
