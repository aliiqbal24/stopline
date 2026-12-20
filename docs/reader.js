// This module is loaded only when a visitor opens the scanner. It reads the
// 4 × 6 labels produced by press/label.py. No camera or uploads are involved.
import { getDocument, GlobalWorkerOptions, PDFWorker } from './vendor/pdf.js'
import { BitArray, Code128Reader } from './vendor/code128.js'
import { loadLabel } from './records.js'

GlobalWorkerOptions.workerSrc = new URL('./vendor/pdf.worker.js', import.meta.url).href

// Read a horizontal scanline through the marks themselves, independently
// of the caption printed below them. The bars occupy y = 83..134 pt.
function barcode(canvas) {
  const width = canvas.width
  const y = (canvas.height * 3) / 4
  const pixels = canvas.getContext('2d').getImageData(0, y, width, 1).data
  const row = new BitArray(width)
  for (let i = 0; i < width; i++) if (pixels[i * 4] < 128) row.set(i)
  return new Code128Reader().decodeRow(y, row).getText()
}

async function decode(worker, data, cell, affected) {
  const task = getDocument({
    worker,
    data,
    stopAtErrors: true,
    disableWorkerRendering: true,
    useSystemFonts: true,
    useWasm: false,
  })
  const canvas = document.createElement('canvas')
  try {
    const doc = await task.promise
    if (doc.numPages !== 1) throw Error('Expected a single label')
    const page = await doc.getPage(1)
    const viewport = page.getViewport({ scale: 2 })
    if (viewport.width !== 576 || viewport.height !== 864) throw Error('Wrong label dimensions')
    canvas.width = viewport.width
    canvas.height = viewport.height
    const context = canvas.getContext('2d', { willReadFrequently: true })
    await page.render({ canvas, canvasContext: context, viewport }).promise
    const key = barcode(canvas)
    const { items } = await page.getTextContent()
    // A carton such as T26 also starts with T. Read the manifest between
    // the printed unit count and the barcode caption.
    const words = items.filter((item) => item.str?.trim())
    const start = words.findIndex((item) => item.str === 'KIT SERIALS')
    const end = words.findIndex((item) => item.str === key)
    const count = String(cell.carton.kits.length).padStart(2, '0')
    if (start < 0 || end <= start + 2 || words[start + 1].str !== `${count} UNITS`)
      throw Error('Label manifest mismatch')
    const kits = words.slice(start + 2, end)
    const serials = kits.map((k) => k.str).sort()
    if (
      key !== `SL-${cell.code}-${cell.seal}` ||
      !items.some((item) => item.str === key) ||
      !items.some((item) => item.str === cell.code)
    )
      throw Error('Barcode or carton mismatch')
    if (!serials.length || serials.join(',') !== [...cell.carton.kits].sort().join(','))
      throw Error('Serial list mismatch')
    const matches = kits
      .filter((k) => affected.includes(k.str))
      .map((k) => ({
        kit: k.str,
        left: k.transform[4] / 288,
        top: 1 - (k.transform[5] + k.height * 0.41) / 432,
        width: k.width / 288,
      }))
    // Retain compressed previews, never a full batch of raster canvases.
    // Each label is small. Chromium can defer toBlob on busy pages for
    // seconds per label. Don't block the whole queue on idle callbacks.
    const image = canvas.toDataURL('image/png')
    if (!image.startsWith('data:image/png;base64,')) throw Error('No label preview')
    return { key, serials, matches, image }
  } finally {
    canvas.width = canvas.height = 1
    await task.destroy()
  }
}

export async function scan(trial, affected, signal, progress) {
  const cells = [...trial.cells.values()].filter((c) => c.result === 'print')
  if (!cells.length || cells.length !== trial.printed) throw Error('Missing print jobs')
  if (!globalThis.crypto?.subtle) throw Error('Load over HTTPS')
  const worker = new PDFWorker()
  const labels = new Map()
  let current
  try {
    // Let initialization settle before cancellation can tear down a worker.
    await worker.promise
    signal.throwIfAborted()
    // Overlap small downloads. One page at a time through PDF.js.
    for (let i = 0; i < cells.length; i += 5) {
      const group = cells.slice(i, i + 5)
      const files = await Promise.all(
        group.map(async (c) => {
          try {
            return await loadLabel(c.job, signal)
          } catch (error) {
            current = c
            throw error
          }
        }),
      )
      for (const [id, cell] of group.entries()) {
        signal.throwIfAborted()
        current = cell
        const { bytes, url } = files[id]
        const label = await decode(worker, bytes, cell, affected)
        signal.throwIfAborted()
        labels.set(cell.code, { ...label, code: cell.code, url })
        progress(labels.size, cells.length)
      }
    }
    return labels
  } catch (error) {
    signal.throwIfAborted()
    throw Error(current ? 'Could not verify ' + current.code + '.' : 'Label reader unavailable.', {
      cause: error,
    })
  } finally {
    worker.destroy()
  }
}
