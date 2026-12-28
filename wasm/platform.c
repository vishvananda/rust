// Match the ABI of the Emscripten-built LLVM objects. WASI preview 1
// provides neither POSIX processes nor delivery of asynchronous signals.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <locale.h>
#include <malloc.h>
#include <pwd.h>
#include <signal.h>
#include <spawn.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>

static int unsupported(void) {
  errno = ENOSYS;
  return -1;
}

int sigemptyset(sigset_t *set) {
  memset(set, 0, sizeof(*set));
  return 0;
}
int sigfillset(sigset_t *set) {
  memset(set, 0xff, sizeof(*set));
  return 0;
}
int sigprocmask(int how, const sigset_t *mask, sigset_t *old) {
  return old ? sigemptyset(old) : 0;
}
int sigaction(int sig, const struct sigaction *action, struct sigaction *old) {
  if (old)
    memset(old, 0, sizeof(*old));
  return unsupported();
}
int sigaltstack(const stack_t *stack, stack_t *old) { return unsupported(); }

long long strtoll_l(const char *s, char **end, int base, locale_t loc) {
  return strtoll(s, end, base);
}
unsigned long long strtoull_l(const char *s, char **end, int base,
                              locale_t loc) {
  return strtoull(s, end, base);
}

void *dlopen(const char *path, int flags) { return NULL; }
void *dlsym(void *handle, const char *name) { return NULL; }
char *dlerror(void) { return "dynamic loading unavailable on WASI"; }
int dlclose(void *handle) { return unsupported(); }

int getpwnam_r(const char *name, struct passwd *pwd, char *buf, size_t len,
               struct passwd **out) {
  *out = NULL;
  return ENOSYS;
}
int getpwuid_r(uid_t uid, struct passwd *pwd, char *buf, size_t len,
               struct passwd **out) {
  *out = NULL;
  return ENOSYS;
}
uid_t getuid(void) { return (uid_t)-1; }
struct mallinfo mallinfo(void) { return (struct mallinfo){0}; }
int getrlimit(int resource, struct rlimit *rl) { return unsupported(); }
int setrlimit(int resource, const struct rlimit *rl) { return unsupported(); }
int posix_spawn_file_actions_init(posix_spawn_file_actions_t *a) {
  return ENOSYS;
}
int posix_spawn_file_actions_destroy(posix_spawn_file_actions_t *a) {
  return ENOSYS;
}
int posix_spawn_file_actions_addopen(posix_spawn_file_actions_t *a, int fd,
                                     const char *path, int flags, mode_t mode) {
  return ENOSYS;
}
int posix_spawn_file_actions_adddup2(posix_spawn_file_actions_t *a, int fd,
                                     int newfd) {
  return ENOSYS;
}
int posix_spawn(pid_t *pid, const char *path,
                const posix_spawn_file_actions_t *a,
                const posix_spawnattr_t *attr, char *const argv[],
                char *const envp[]) {
  return ENOSYS;
}
pid_t fork(void) { return unsupported(); }
pid_t setsid(void) { return unsupported(); }
int execv(const char *path, char *const argv[]) { return unsupported(); }
int execve(const char *path, char *const argv[], char *const envp[]) {
  return unsupported();
}
unsigned alarm(unsigned seconds) { return 0; }
pid_t wait4(pid_t p, int *status, int opts, struct rusage *usage) {
  return unsupported();
}
int kill(pid_t pid, int sig) { return unsupported(); }
pid_t wait(int *status) { return unsupported(); }
