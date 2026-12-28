#include "lld/Common/Driver.h"
LLD_HAS_DRIVER(wasm)
extern "C" int wasm_lld(size_t argc, const char **argv) {
  return lld::wasm::link({argv, argc}, llvm::outs(), llvm::errs(), false, false)
             ? 0
             : 1;
}
