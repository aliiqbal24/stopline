import { build } from 'esbuild'
import { copyFileSync, mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
process.chdir(fileURLToPath(new URL('./', import.meta.url)))
const directory = '../docs/vendor'
mkdirSync(directory, { recursive: true })
const source = 'node_modules/pdfjs-dist'
for (const [name, dest] of [
  ['build/pdf.min.mjs', 'pdf.js'],
  ['build/pdf.worker.min.mjs', 'pdf.worker.js'],
  ['LICENSE', 'PDFjs-LICENSE.txt'],
])
  copyFileSync(source + '/' + name, directory + '/' + dest)
copyFileSync('node_modules/@zxing/library/LICENSE', directory + '/ZXing-LICENSE.txt')
copyFileSync('node_modules/ts-custom-error/LICENSE', directory + '/ts-custom-error-LICENSE.txt')
await build({
  stdin: {
    contents: `
  export {default as Code128Reader} from '@zxing/library/es2015/core/oned/Code128Reader.js'
  export {default as BitArray} from '@zxing/library/es2015/core/common/BitArray.js'
  `,
    resolveDir: process.cwd(),
  },
  bundle: true,
  format: 'esm',
  platform: 'browser',
  minify: true,
  legalComments: 'inline',
  banner: {
    js: '/*! @zxing/library 0.23.0 | ZXing authors | Code 128 subset, bundled and minified for Stopline | Apache 2.0, see ZXing-LICENSE.txt | Includes ts-custom-error, MIT, see ts-custom-error-LICENSE.txt */',
  },
  outfile: directory + '/code128.js',
})
