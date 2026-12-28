// Serve only the module, test worker and matching WASI target libraries.
import { execFileSync } from 'node:child_process'
import { once } from 'node:events'
import { createReadStream, readdirSync, statSync } from 'node:fs'
import { createServer } from 'node:http'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const here = fileURLToPath(new URL('.', import.meta.url))
const compiler = process.env.RUSTC_WASI_MODULE || join(here, '../build/wasm-host/wasm32-wasip1/release/rustc-wasi.wasm')
const lib = execFileSync('rustc', ['+1.101.0', '--print', 'target-libdir', '--target', 'wasm32-wasip1'],
  { encoding: 'utf8' }).trim()
const shim = join(here, 'node_modules/@bjorn3/browser_wasi_shim/dist')
const routes = new Map([['/worker.js', join(here, 'worker.js')], ['/rustc.wasm', compiler]])
for (const file of readdirSync(shim).filter(f => f.endsWith('.js'))) {
  routes.set('/shim/' + file, join(shim, file))
}
const files = readdirSync(lib, { recursive: true }).filter(f => /\.(rlib|rmeta|a|o)$/.test(f))
for (const file of files) routes.set('/sysroot/' + file, join(lib, file))
for (const file of routes.values()) statSync(file)

const server = createServer((req, res) => {
  if (req.url === '/') {
    res.writeHead(200, { 'Content-Type': 'text/html' })
    return res.end('<!doctype html><title>rustc WASI test</title>')
  }
  const path = routes.get(req.url)
  if (!path) {
    res.writeHead(404)
    return res.end()
  }
  const type = path.endsWith('.js') ? 'text/javascript'
    : path.endsWith('.wasm') ? 'application/wasm' : 'application/octet-stream'
  res.writeHead(200, { 'Content-Type': type })
  createReadStream(path).pipe(res)
})
const browser = await chromium.launch()
try {
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  const page = await browser.newPage()
  await page.goto('http://127.0.0.1:' + server.address().port + '/')
  const result = await page.evaluate(files => new Promise((resolve, reject) => {
    const worker = new Worker('./worker.js', { type: 'module' })
    const timer = setTimeout(() => reject(Error('compiler worker timed out')), 180000)
    worker.onerror = e => reject(Error(e.message))
    worker.onmessage = ({ data }) => {
      clearTimeout(timer)
      if (data.error) reject(Error(data.error))
      else resolve(data)
    }
    worker.postMessage(files)
  }), files)
  console.log(result)
} finally {
  await browser.close()
  server.close()
}
