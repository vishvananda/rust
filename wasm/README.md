# Rust 1.101.0 as a WASI command

This experimental fork runs the Rust compiler, the WebAssembly LLVM backend
and wasm-ld in one WebAssembly instance. It targets `wasm32-wasip1`. A browser
can mount its inputs in memory and run the compiler in an ordinary Web Worker.
The module imports only `wasi_snapshot_preview1`.

The compiler sources start at Rust commit
[4fe83d837](https://github.com/rust-lang/rust/commit/4fe83d837d4fb63f0c49e9bf5c74ea07cb8ced25).
The LLVM and LLD objects come from incpption’s LLVM 22.1.2 build. The stock
Rust release uses LLVM 23.1.8. Identify this as a fork in comparisons.

## Build on Linux

Use a checkout of this branch, Python 3.12 or newer, WASI SDK 34, the generated
development headers for LLVM 22.1.2, and the prepared `clang-v09` directory
from incpption. The latter must include `manifest.json`, `inputs/wasi-obj`,
`inputs/llvm-project` and `inputs/emscripten/cache/sysroot`. The script reuses
the matching C++ runtime and 1,617 LLVM and LLD object files. It does not
download or build those inputs.

```sh
rustup toolchain install 1.101.0 --profile minimal --target wasm32-wasip1
python3 wasm/build.py --sdk /opt/wasi-sdk \
    --llvm-include /usr/lib/llvm-22/include \
    --clang-build "$HOME/incpption/build/clang-v09"
```

The output is `build/wasm-host/wasm32-wasip1/release/rustc-wasi.wasm`.
The small Cargo workspace builds the driver directly. Normal Rust bootstrap
is unnecessary. Use the matching target libraries from
`rustc +1.101.0 --print target-libdir --target wasm32-wasip1`, preserving
the `self-contained` directory. The module expects these under
`/lib/rustlib/wasm32-wasip1/lib` unless you supply `--sysroot`.
User code that requires native libraries must provide those archives and
their search paths.

## Test in Chromium

Use Node 22 or newer. From the repository root, run the following commands.

```sh
cd wasm
npm ci
npx playwright install chromium --only-shell
npm test
```

The test serves files on loopback. The browser worker checks the compiler
version, builds a Rust library, emits a relocatable object and compiles an
executable with 1, 4 and 16 codegen units. It executes all three binaries and
checks their output. It also checks that invalid Rust receives error E0308.
The server supplies source-independent inputs. All code generation, linking
and execution happen in the browser.

### Optimize the browser host

For browser deployment, run Binaryen 131 once on the linked compiler. The
Rust and C++ sources are already compiled at level 3. Binaryen can optimize
across the linked Wasm module and reduce the amount of code Chromium has
to compile. This step leaves the programs you compile with rustc untouched.
Run from the repository root with `wasm-opt` on PATH.

```sh
binary=build/wasm-host/wasm32-wasip1/release/rustc-wasi.wasm
wasm-opt --all-features -O3 "$binary" -o "$binary.opt.wasm"
RUSTC_WASI_MODULE="$PWD/$binary.opt.wasm" npm --prefix wasm test
```

When comparing compilers, apply the same post-link settings to each Wasm
host. If a packaging step already does this, supply the original binary.

## Execution model and limits

* Each compiler invocation uses a fresh instance. One worker owns both the
  WASI filesystem and the compiler. No cross-origin isolation is required.
* Codegen units partition the crate. The driver queues them before running
  LLVM serially. More units can retain more IR at once. This build cannot
  measure parallel frontend or parallel LLVM speedups.
* LLD runs in process. The build redirects only the Emscripten objects'
  filesystem calls to adapters for WASI flags, metadata and memory mapping.
  Asynchronous signals and subprocesses are unavailable.
* The linked backend emits WebAssembly. Dynamic libraries, host proc macros,
  Enzyme, offload plug-ins and external linkers are unsupported. Cargo and
  build scripts are outside this driver.
* The browser harness exercises trusted test inputs. It is a development test,
  with no resource isolation beyond the browser worker and the in-memory
  filesystem.

This is an LLM-assisted experiment for the personal fork. Keep these changes
out of upstream rust-lang/rust pull requests.
