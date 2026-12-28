import { ConsoleStdout, Directory, File, OpenFile, PreopenDirectory, WASI, wasi } from './shim/index.js'

const encode = str => new TextEncoder().encode(str)
const decode = bytes => new TextDecoder().decode(bytes)

async function run(module, root, args) {
  let output = ''
  const log = () => new ConsoleStdout(bytes => { output += decode(bytes) })
  const host = new WASI(args, ['TMPDIR=/tmp', 'RUSTC_ICE=0'], [
    new OpenFile(new File([])), log(), log(), new PreopenDirectory('/', root),
  ], { debug: false })
  // The shim reports ENOTSUP even for ordinary files. Rust expects EINVAL.
  host.wasiImport.path_readlink = (fd, ptr, len) => {
    const path = decode(new Uint8Array(instance.exports.memory.buffer, ptr, len))
    return host.fds[fd].path_lookup(path, 0).ret || wasi.ERRNO_INVAL
  }
  const instance = await WebAssembly.instantiate(module, { wasi_snapshot_preview1: host.wasiImport })
  try {
    const status = host.start(instance)
    if (status !== 0) throw Error(args[0] + ' exited with ' + status)
  } catch (error) {
    throw Error(output + '\n' + error.message)
  }
  return { output, memory: instance.exports.memory.buffer.byteLength }
}

async function test(files) {
  const module = await WebAssembly.compileStreaming(fetch('rustc.wasm'))
  const { output: version } = await run(module, new Map(), ['rustc', '-vV'])
  for (const text of ['rustc 1.101.0', 'host: wasm32-wasip1', 'LLVM version: 22.1.2']) {
    if (!version.includes(text)) throw Error(version)
  }
  const root = new Map([['tmp', new Directory([])]])
  await Promise.all(files.map(async name => {
    const response = await fetch('sysroot/' + name)
    if (!response.ok) throw Error('Missing ' + name)
    const data = new Uint8Array(await response.arrayBuffer())
    const path = ('lib/rustlib/wasm32-wasip1/lib/' + name).split('/')
    let dir = root
    for (const part of path.slice(0, -1)) {
      if (!dir.has(part)) dir.set(part, new Directory([]))
      dir = dir.get(part).contents
    }
    dir.set(path.at(-1), new File(data, { readonly: true }))
  }))
  root.set('numbers.rs', new File(encode('pub fn values() -> Vec<u32> { (0..10).collect() }')))
  root.set('main.rs', new File(encode(`
    fn main() {
        let mut data = numbers::values();
        data.reverse();
        println!("Sum = {}", data.iter().sum::<u32>());
    }
  `)))
  const compile = (...args) => run(module, root, [
    'rustc', '--sysroot', '/', '--edition=2024', '--target', 'wasm32-wasip1', '-Cpanic=abort', '-Copt-level=3', ...args,
  ])
  await compile('numbers.rs', '--crate-type=rlib', '-Ccodegen-units=1', '-o', 'libnumbers.rlib')
  const main = ['main.rs', '--extern', 'numbers=libnumbers.rlib']
  await compile(...main, '--emit=obj', '-Ccodegen-units=1', '-o', 'main.o')
  const object = root.get('main.o')?.data
  if (!object?.length || decode(object.slice(0, 4)) !== '\0asm') throw Error('Missing Wasm object')
  const results = []
  for (const units of [1, 4, 16]) {
    const file = 'app' + units + '.wasm'
    const { memory } = await compile(...main, '-Ccodegen-units=' + units, '-o', file)
    const bytes = root.get(file).data
    const program = await WebAssembly.compile(bytes)
    const { output } = await run(program, new Map(), ['app'])
    if (output !== 'Sum = 45\n') throw Error('Unexpected output ' + output)
    results.push({ units, memory, bytes: bytes.length, output })
  }
  root.set('invalid.rs', new File(encode('fn main() { let _: i32 = "bad"; }')))
  try {
    await compile('invalid.rs', '-o', 'invalid.wasm')
    throw Error('rustc accepted a type error')
  } catch (error) {
    if (!error.message.includes('E0308') || root.has('invalid.wasm')) throw error
  }
  return { version, objectBytes: object.length, results, diagnostic: 'E0308' }
}

self.onmessage = async ({ data }) => {
  try {
    self.postMessage(await test(data))
  } catch (error) {
    self.postMessage({ error: error.stack })
  }
}
