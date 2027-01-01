import { onTestFinished, vi } from 'vitest'

interface Saved {
  name: string
  type: string
  text: string
}

/** Collects the files that a test lets the browser save. Call it before the button is used. */
export function catchSaved(): Saved[] {
  const saved: Saved[] = []
  const blobs: Blob[] = []
  URL.createObjectURL = (blob) => `blob:${blobs.push(blob as Blob) - 1}`
  URL.revokeObjectURL = () => undefined
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    const name = this.download
    const blob = blobs[Number(this.href.slice('blob:'.length))]
    void blob.text().then((text) => saved.push({ name, type: blob.type, text }))
  })
  onTestFinished(() => click.mockRestore())
  return saved
}
