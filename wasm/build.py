"""Build a single WASI preview 1 rustc with LLVM and wasm-ld linked in."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "build/wasm-host"
TARGET = "wasm32-wasip1"
VERSION = "1.101.0"
REV = "4fe83d837d4fb63f0c49e9bf5c74ea07cb8ced25"
BINARY = OUT / TARGET / "release/rustc-wasi.wasm"


def run(*args, **kwargs):
    subprocess.run(args, check=True, cwd=HERE, **kwargs)


def llvm_archive(bin_dir, inputs):
    manifest = json.loads((inputs.parent / "manifest.json").read_text())
    if manifest["revision"] != "llvmorg-22.1.2":
        raise ValueError("Expected incpption's llvmorg-22.1.2 objects")
    prefixes = ("llvm-project/llvm/", "llvm-project/lld/wasm/", "llvm-project/lld/Common/")
    files = [inputs / "wasi-obj" / Path(row["output"]).name
             for row in manifest["commands"] if row["source"].startswith(prefixes)]
    if len(files) != 1617 or len(set(files)) != len(files):
        raise ValueError("Unexpected LLVM or LLD object list")
    # Only redirect references in Emscripten objects. WASI libc and Rust use
    # their own open flags and stat layout, including inside the adapters.
    symbols = {"open", "stat", "fstat", "lstat", "mmap", "posix_madvise"}
    nm = subprocess.check_output([bin_dir / "llvm-nm", "-u", "--print-file-name", *files], text=True)
    wrap = {}
    for line in nm.splitlines():
        match = re.fullmatch(r"(.+):\s+U (\w+)", line)
        if match and match[2] in symbols:
            wrap.setdefault(Path(match[1]), []).append("--wrap=" + match[2])
    if not wrap:
        raise ValueError("No LLVM filesystem calls found")
    for index, obj in enumerate(files):
        if obj in wrap:
            files[index] = OUT / obj.name
            run(bin_dir / "wasm-ld", "-r", *wrap[obj], obj, "-o", files[index])
    archive = OUT / "libLLVM-wasm.a"
    archive.unlink(missing_ok=True)
    run(bin_dir / "llvm-ar", "crsT", archive, *files)
    return archive


def wrappers(bin_dir, inputs, include):
    config = OUT / "include/llvm/Config"
    config.mkdir(parents=True, exist_ok=True)
    header = (include / "llvm/Config/llvm-config.h").read_text()
    if '#define LLVM_VERSION_STRING "22.1.2"' not in header:
        raise ValueError("Expected generated LLVM 22.1.2 headers")
    header = re.sub(r"^#define LLVM_(NATIVE_.*|ENABLE_DUMP.*)$", "", header, flags=re.M)
    header = re.sub(r'(#define LLVM_(?:HOST|DEFAULT_TARGET)_TRIPLE) ".*"',
                    r'\1 "wasm32-unknown-emscripten"', header)
    header = header.replace("LLVM_ENABLE_THREADS 1", "LLVM_ENABLE_THREADS 0")
    (config / "llvm-config.h").write_text(header)
    for name, macro in [("Targets", "TARGET"), ("AsmPrinters", "ASM_PRINTER"),
                        ("AsmParsers", "ASM_PARSER"), ("Disassemblers", "DISASSEMBLER")]:
        (config / f"{name}.def").write_text(f"LLVM_{macro}(WebAssembly)\n")

    root = inputs / "emscripten/cache/sysroot"
    common = ["--target=wasm32-unknown-emscripten", f"--sysroot={root}",
              "-isystem", root / "include/compat", "-O3", "-c"]
    run(bin_dir / "clang", *common, "platform.c", "-o", OUT / "platform.o")
    run(bin_dir / "clang", "--target=" + TARGET, "-O3", "-D_WASI_EMULATED_MMAN",
        "-c", "files.c", "-o", OUT / "files.o")

    def compile_cpp(src):
        obj = OUT / src.with_suffix(".o").name
        run(bin_dir / "clang++", *common, "-isystem", root / "include/c++/v1",
            "-D_GNU_SOURCE", "-DNDEBUG", "-std=c++17", "-fno-exceptions",
            "-I", OUT / "include", "-I", inputs / "llvm-project/llvm/include",
            "-I", inputs / "llvm-project/lld/include", "-I", include, src, "-o", obj)
        return obj

    wrapper = HERE.parent / "compiler/rustc_llvm/llvm-wrapper"
    sources = sorted(wrapper.glob("*.cpp"))
    with ThreadPoolExecutor(max_workers=6) as pool:
        *objects, lld = pool.map(compile_cpp, [*sources, HERE / "lld.cpp"])
    run(bin_dir / "llvm-ar", "crs", OUT / "libllvm-wrapper.a", *objects)
    return [lld, OUT / "platform.o", OUT / "files.o"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, default=os.environ.get("WASI_SDK_PATH", "/opt/wasi-sdk"))
    parser.add_argument("--clang-build", type=Path, default=Path.home() / "incpption/build/clang-v09")
    parser.add_argument("--llvm-include", type=Path, default="/usr/lib/llvm-22/include")
    parser.add_argument("-j", type=int, default=16)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    sdk = args.sdk.resolve()
    inputs = args.clang_build.resolve() / "inputs"
    runtime = inputs / "emscripten/cache/sysroot/lib/wasm32-emscripten"
    libc = sdk / "share/wasi-sysroot/lib" / TARGET
    archive = llvm_archive(sdk / "bin", inputs)
    objects = wrappers(sdk / "bin", inputs, args.llvm_include.resolve())
    libs = [archive, runtime / "libc++-noexcept.a", runtime / "libc++abi-debug-noexcept.a"]
    libs += [libc / f"libwasi-emulated-{name}.a" for name in ("mman", "process-clocks", "getpid", "signal")]
    env = dict(os.environ, RUSTC_BOOTSTRAP="1", RUSTC_INSTALL_BINDIR="bin",
               RUSTC_WASI_LLVM=str(OUT), CFG_DEFAULT_CODEGEN_BACKEND="llvm",
               CFG_DISABLE_UNSTABLE_FEATURES="1", CFG_COMPILER_HOST_TRIPLE=TARGET,
               CFG_RELEASE_CHANNEL="stable", CFG_RELEASE=VERSION, CFG_VER_HASH=REV,
               CFG_VER_DATE="2026-12-22", CFG_VERSION=f"{VERSION} ({REV[:9]} 2026-12-22)",
               CARGO_TARGET_DIR=str(OUT),
               CARGO_TARGET_WASM32_WASIP1_RUSTFLAGS="-C link-arg=-z -C link-arg=stack-size=67108864")
    run("cargo", "+" + VERSION, "rustc", "--release", "--locked", "--target", TARGET,
        "-j", str(args.j), "--", *[f"-Clink-arg={obj}" for obj in objects + libs], env=env)
    print(BINARY)


if __name__ == "__main__":
    main()
