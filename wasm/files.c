#include <errno.h>
#include <fcntl.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

// wasm-ld redirects only LLVM's Emscripten calls to these adapters. The
// access modes and flags below are from Emscripten 4.0.9 bits/fcntl.h.
int __wrap_open(const char *path, int f, ...) {
  if ((f & 3) == 3) {
    errno = EINVAL;
    return -1;
  }
  int flags = ((f & 3) == 2   ? O_RDWR
               : (f & 3) == 1 ? O_WRONLY
                              : O_RDONLY) |
              ((f & 0100) ? O_CREAT : 0) | ((f & 0200) ? O_EXCL : 0) |
              ((f & 01000) ? O_TRUNC : 0) | ((f & 02000) ? O_APPEND : 0) |
              ((f & 0400000) ? O_NOFOLLOW : 0) |
              ((f & 0200000) ? O_DIRECTORY : 0);
  return open(path, flags, 0666);
}

// Layout of the wasm32 Emscripten stat returned to LLVM.
typedef struct {
  uint32_t dev;
  uint32_t mode, nlink, uid, gid;
  uint32_t rdev;
  int64_t size;
  int32_t blksize;
  int32_t blocks;
  struct timespec atim, mtim, ctim;
  uint64_t ino;
} EStat;
_Static_assert(sizeof(EStat) == 96 && offsetof(EStat, size) == 24 &&
                   offsetof(EStat, ino) == 88,
               "unexpected Emscripten stat layout");

static int convert_stat(int status, struct stat *s, EStat *out) {
  if (!status)
    *out =
        (EStat){s->st_dev,  s->st_mode, s->st_nlink,   s->st_uid,    s->st_gid,
                s->st_rdev, s->st_size, s->st_blksize, s->st_blocks, s->st_atim,
                s->st_mtim, s->st_ctim, s->st_ino};
  return status;
}
int __wrap_fstat(int fd, EStat *out) {
  struct stat s;
  return convert_stat(fstat(fd, &s), &s, out);
}
int __wrap_stat(const char *path, EStat *out) {
  struct stat s;
  return convert_stat(stat(path, &s), &s, out);
}
int __wrap_lstat(const char *path, EStat *out) {
  struct stat s;
  return convert_stat(lstat(path, &s), &s, out);
}

// LLVM falls back to read/write for files. Its in-memory output buffer
// still needs anonymous mappings from wasi-libc's mmap emulation.
void *__wrap_mmap(void *addr, size_t len, int prot, int flags, int fd,
                  off_t offset) {
  if (fd == -1 && !addr && !offset)
    return mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS,
                -1, 0);
  errno = ENOSYS;
  return MAP_FAILED;
}
int __wrap_posix_madvise(void *addr, size_t len, int advice) { return ENOSYS; }
