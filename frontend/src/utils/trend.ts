/**
 * Draws a line in a square of 100 by 100. It goes in steps, because a total stays the same until
 * the next version, and it stops where a total isn't known.
 */
export function stepLine(places: number[], values: (number | null)[], most: number): string {
  let path = ''
  let before: number | null = null
  values.forEach((value, index) => {
    // A known total holds until this version, also when this one's own total isn't known.
    if (before !== null) path += `H${places[index]}`
    if (value !== null) {
      const top = most === 0 ? 100 : 100 - (value / most) * 100
      path += before === null ? `M${places[index]} ${top}` : `V${top}`
    }
    before = value
  })
  return path
}
