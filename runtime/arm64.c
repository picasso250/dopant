// POSIX boundary for the shared Dopant runtime. Numbers and record layouts
// here describe its existing Linux x86-64 interface, not host syscall IDs.
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <poll.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#ifdef __linux__
#include <sys/random.h>
#endif

extern void dp_enter(long *) __attribute__((noreturn));

int main(int argc, char **argv, char **env) {
    size_t n = 0, stack = 64 << 20;
    while (env[n]) n++;
    size_t page = sysconf(_SC_PAGESIZE);
    char *mem = mmap(NULL, page + stack + (argc + n + 3) * sizeof(long),
                     PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (mem == MAP_FAILED || mprotect(mem, page, PROT_NONE)) return 125;
    long *top = (long *)(mem + page + stack);
    top[0] = argc;
    memcpy(top + 1, argv, (argc + 1) * sizeof(long));
    memcpy(top + argc + 2, env, (n + 1) * sizeof(long));
    dp_enter(top);
}

static int open_flags(long f) {
    return (f & 3) | (f & 64 ? O_CREAT : 0) | (f & 128 ? O_EXCL : 0) |
           (f & 512 ? O_TRUNC : 0) | (f & 1024 ? O_APPEND : 0) |
           (f & 2048 ? O_NONBLOCK : 0) | (f & 65536 ? O_DIRECTORY : 0) |
           (f & 131072 ? O_NOFOLLOW : 0) | (f & 524288 ? O_CLOEXEC : 0);
}

// Both directory walkers read one directory to completion before recursing.
static DIR *listing;
static int listing_fd;
static long entries(int fd, char *out, long cap) {
    if (!listing) {
        int copy = dup(fd);
        if (copy < 0) return -1;
        listing = fdopendir(copy);
        if (!listing) { close(copy); return -1; }
        listing_fd = fd;
    }
    long used = 0;
    while (cap - used >= 1048) {
        errno = 0;
        struct dirent *e = readdir(listing);
        if (!e) return errno ? -1 : used;
        size_t len = strlen(e->d_name) + 1;
        uint16_t size = (19 + len + 7) & ~7;
        if (size > cap - used) { errno = EOVERFLOW; return -1; }
        memcpy(out + used + 16, &size, 2);
        out[used + 18] = e->d_type;
        memcpy(out + used + 19, e->d_name, len);
        used += size;
    }
    return used;
}

static int configure_socket(int fd, long flags) {
    if (fd < 0) return -1;
    if ((flags & 524288) && fcntl(fd, F_SETFD, FD_CLOEXEC)) goto fail;
    if ((flags & 2048) && fcntl(fd, F_SETFL, O_NONBLOCK)) goto fail;
#ifdef __APPLE__
    int on = 1;
    if (setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &on, sizeof on)) goto fail;
#endif
    return fd;
fail:
    close(fd);
    return -1;
}

long dp_sys(long *r) {
    long nr = r[0], a = r[7], b = r[6], c = r[2], rc;
    void *p = (void *)a, *q = (void *)b;
    switch (nr) {
    case 0: rc = read(a, q, c); break;
    case 1: rc = write(a, q, c); break;
    case 2: rc = open(p, open_flags(b), (mode_t)c); break;
    case 3:
        if (listing && listing_fd == a) { closedir(listing); listing = NULL; }
        rc = close(a); break;
    case 5: case 6: {
        struct stat st;
        rc = nr == 5 ? fstat(a, &st) : lstat(p, &st);
        if (rc) break;
        long *s = q;
        s[3] = st.st_mode;
        s[6] = st.st_size;
#ifdef __APPLE__
        s[11] = st.st_mtimespec.tv_sec;
        s[12] = st.st_mtimespec.tv_nsec;
#else
        s[11] = st.st_mtim.tv_sec;
        s[12] = st.st_mtim.tv_nsec;
#endif
        break;
    }
    case 7: rc = poll(p, b, c); break;
    case 8: rc = lseek(a, b, c); break;
    case 9: rc = (long)mmap(NULL, b, c, MAP_PRIVATE | MAP_ANON, -1, 0); break;
    case 10: rc = mprotect(p, b, c); break;
    case 11: rc = munmap(p, b); break;
    case 22: case 293: {
        int *fds = p;
        rc = pipe(fds);
        if (!rc && nr == 293) {
            if (fcntl(fds[0], F_SETFD, FD_CLOEXEC) || fcntl(fds[1], F_SETFD, FD_CLOEXEC)) {
                close(fds[0]); close(fds[1]); return -errno;
            }
        }
        break;
    }
    case 28: rc = madvise(p, b, MADV_DONTNEED); break;
    case 33: rc = dup2(a, b); break;
    case 35: rc = nanosleep(p, q); break;
    case 39: return getpid();
    case 41: rc = configure_socket(socket(a, b & 15, c), b); break;
    case 42: case 49: {
        if (c != sizeof(struct sockaddr_in)) return -EINVAL;
        struct sockaddr_in addr;
        memcpy(&addr, q, sizeof addr);
#ifdef __APPLE__
        addr.sin_len = sizeof addr;
        addr.sin_family = AF_INET;
#endif
        rc = nr == 42 ? connect(a, (void *)&addr, sizeof addr) : bind(a, (void *)&addr, sizeof addr);
        break;
    }
    case 44:
#ifdef __APPLE__
        rc = send(a, q, c, 0);
#else
        rc = send(a, q, c, MSG_NOSIGNAL);
#endif
        break;
    case 45: rc = recv(a, q, c, r[10] & 32 ? MSG_TRUNC : 0); break;
    case 50: rc = listen(a, b); break;
    case 51: rc = getsockname(a, q, (void *)c); break;
    case 288: rc = configure_socket(accept(a, NULL, NULL), r[10]); break;
    case 57: rc = fork(); break;
    case 59: rc = execve(p, q, (void *)c); break;
    case 61: rc = waitpid(a, q, c); break;
    case 62: rc = kill(a, b); break;
    case 72:
        if (b == 3) {
            rc = fcntl(a, F_GETFL);
            if (rc != -1) return rc & O_NONBLOCK ? 2048 : 0;
        } else if (b == 4) rc = fcntl(a, F_SETFL, open_flags(c));
        else return -EINVAL;
        break;
    case 74: rc = fsync(a); break;
    case 77: rc = ftruncate(a, b); break;
    case 79: return getcwd(p, b) ? (long)strlen(p) + 1 : -errno;
    case 80: rc = chdir(p); break;
    case 82: rc = rename(p, q); break;
    case 83: rc = mkdir(p, b); break;
    case 84: rc = rmdir(p); break;
    case 87: rc = unlink(p); break;
    case 90: rc = chmod(p, b); break;
    case 91: rc = fchmod(a, b); break;
    case 217: rc = entries(a, q, c); break;
    case 228: rc = clock_gettime(a ? CLOCK_MONOTONIC : CLOCK_REALTIME, q); break;
    case 231: _exit(a);
    case 318:
#ifdef __APPLE__
        arc4random_buf(p, b);
        return b;
#else
        rc = getrandom(p, b, 0); break;
#endif
    default: return -ENOSYS;
    }
    if (rc != -1) return rc;
    // The portable libraries interpret the Linux error numbers.
    switch (errno) {
    case EAGAIN: return -11;
    case ECONNREFUSED: return -111;
    case ECONNRESET: return -104;
    case EADDRINUSE: return -98;
    case ETIMEDOUT: return -110;
    case ENOTEMPTY: return -39;
    case ELOOP: return -40;
    default: return -errno;
    }
}
