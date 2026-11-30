/* Controlled external-memory acceptance probe; never accepts a PID or address. */
#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/types.h>
#include <sys/uio.h>
#include <sys/wait.h>
#include <unistd.h>

#define MAX_CHILDREN 4
#define BUFFER_BYTES 4096
#define ACK_DEADLINE_MS 1000

struct child { pid_t pid; int request[2], ack[2]; unsigned last; int retired; };

static int transfer(int fd, void *data, size_t size, int writing) {
    unsigned char *cursor = data;
    while (size) {
        ssize_t n = writing ? write(fd, cursor, size) : read(fd, cursor, size);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return -1;
        cursor += n;
        size -= (size_t)n;
    }
    return 0;
}

static void child_loop(struct child *children, unsigned count, unsigned index,
                       unsigned char *buffer, pid_t parent) {
    if (prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != parent) _exit(1);
    close(STDIN_FILENO); close(STDOUT_FILENO); close(STDERR_FILENO);
    for (unsigned i = 0; i < count; ++i) {
        close(children[i].request[1]); close(children[i].ack[0]);
        if (i != index) { close(children[i].request[0]); close(children[i].ack[1]); }
    }
    unsigned sequence;
    unsigned char ack = 1;
    while (!transfer(children[index].request[0], &sequence, sizeof(sequence), 0)) {
        for (size_t j = 0; j < BUFFER_BYTES; ++j)
            ((volatile unsigned char *)buffer)[j] = (unsigned char)((index + 1) * 17 + sequence);
        if (transfer(children[index].ack[1], &ack, sizeof(ack), 1)) break;
    }
    _exit(0);
}

int main(int argc, char **argv) {
    if (getuid() != 0 || geteuid() != 0) return 77;
    if (argc == 2 && !strcmp(argv[1], "--check"))
        return puts("root-child-probe-v2") < 0 ? 74 : 0;
    if (argc != 4 || strcmp(argv[1], "--session") || strlen(argv[2]) != 32 ||
        strspn(argv[2], "0123456789abcdef") != 32 || strlen(argv[3]) != 1 ||
        argv[3][0] < '1' || argv[3][0] > '4') return 64;
    unsigned count = (unsigned)(argv[3][0] - '0');
    unsigned char *buffer = mmap(NULL, BUFFER_BYTES, PROT_READ | PROT_WRITE,
                                 MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (buffer == MAP_FAILED) return 74;
    memset(buffer, 0, BUFFER_BYTES);
    struct child children[MAX_CHILDREN] = {0};
    for (unsigned i = 0; i < count; ++i) {
        if (pipe(children[i].request) || pipe(children[i].ack)) return 74;
    }
    signal(SIGPIPE, SIG_IGN);
    alarm(90);
    pid_t parent = getpid();
    int status = 0;
    for (unsigned i = 0; i < count; ++i) {
        pid_t pid = fork();
        if (pid == 0) child_loop(children, count, i, buffer, parent);
        if (pid < 0) { status = 74; goto cleanup; }
        children[i].pid = pid;
    }
    for (unsigned i = 0; i < count; ++i) {
        close(children[i].request[0]); close(children[i].ack[1]);
    }
    setvbuf(stdout, NULL, _IOLBF, 0);
    printf("HELLO %s %u\n", argv[2], count);
    for (unsigned i = 0; i < count; ++i)
        printf("CHILD %u %ld %llx %u\n", i, (long)children[i].pid,
               (unsigned long long)(uintptr_t)buffer, BUFFER_BYTES);
    puts("READY");
    char line[128];
    while (fgets(line, sizeof(line), stdin)) {
        if (!strcmp(line, "QUIT\n")) break;
        unsigned index, sequence; int end = 0;
        if (sscanf(line, "SNAP %u %u%n", &index, &sequence, &end) != 2 ||
            strcmp(line + end, "\n") || index >= count || sequence < 1 || sequence > 120 ||
            sequence <= children[index].last) { status = 64; break; }
        children[index].last = sequence;
        if (children[index].retired) {
            printf("ERROR %u %u process_changed\n", index, sequence);
            continue;
        }
        unsigned char ack = 0, data[BUFFER_BYTES];
        int ready = -1;
        if (!transfer(children[index].request[1], &sequence, sizeof(sequence), 1)) {
            struct pollfd poll_ack = {children[index].ack[0], POLLIN, 0};
            ready = poll(&poll_ack, 1, ACK_DEADLINE_MS);
            if (!ready) {
                // An overdue ACK must never be consumed as a later sequence.
                children[index].retired = 1;
                kill(children[index].pid, SIGKILL);
                printf("ERROR %u %u timeout\n", index, sequence);
                continue;
            }
        }
        if (ready < 0 || transfer(children[index].ack[0], &ack, sizeof(ack), 0) || ack != 1) {
            siginfo_t exited = {0};
            /* Keep the child unreaped so its numeric PID cannot be recycled during the session. */
            int observed = waitid(P_PID, (id_t)children[index].pid, &exited, WEXITED | WNOHANG | WNOWAIT);
            printf("ERROR %u %u %s\n", index, sequence,
                   !observed && exited.si_pid == children[index].pid ? "process_changed" : "read_failed");
            continue;
        }
        /* Only the direct, unreaped child and the inherited, explicitly owned buffer. */
        struct iovec local = {data, BUFFER_BYTES}, remote = {buffer, BUFFER_BYTES};
        ssize_t got = process_vm_readv(children[index].pid, &local, 1, &remote, 1, 0);
        if (got <= 0 || (size_t)got > BUFFER_BYTES) {
            const char *reason = got < 0 && (errno == EPERM || errno == EACCES) ? "permission_denied" :
                                 got < 0 && errno == ENOSYS ? "unsupported" :
                                 got < 0 && errno == ESRCH ? "process_changed" : "read_failed";
            printf("ERROR %u %u %s\n", index, sequence, reason); continue;
        }
        printf("DATA %u %u ", index, sequence);
        for (ssize_t j = 0; j < got; ++j) printf("%02x", (unsigned)data[j]);
        putchar('\n');
    }
cleanup:
    for (unsigned i = 0; i < count; ++i) if (children[i].pid > 0) kill(children[i].pid, SIGKILL);
    for (unsigned i = 0; i < count; ++i) if (children[i].pid > 0) {
        while (waitpid(children[i].pid, NULL, 0) < 0 && errno == EINTR) {}
    }
    munmap(buffer, BUFFER_BYTES);
    return status;
}
