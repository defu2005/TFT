/* Snapshot three pages allocated by this process using the kernel's write path. */
#define _DEFAULT_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#if defined(TFT_OWNED_TELEMETRY) && defined(__ANDROID__)
#include <android/log.h>
#endif

struct region {
    const char *name;
    int protection;
    unsigned char value;
};

static const struct region regions[] = {
    {"rw", PROT_READ | PROT_WRITE, 0x41},
    {"ro", PROT_READ, 0x42},
    {"none", PROT_NONE, 0x43},
};

static int fail(const char *operation)
{
    perror(operation);
    return 1;
}

static long long milliseconds(void)
{
    struct timespec stamp;
    if (clock_gettime(CLOCK_MONOTONIC, &stamp) == -1)
        exit(fail("clock_gettime"));
    return (long long)stamp.tv_sec * 1000 + stamp.tv_nsec / 1000000;
}

#ifdef TFT_OWNED_TELEMETRY
static void fixture_telemetry(unsigned char *memory, const char *nonce, unsigned sequence)
{
    const unsigned step = sequence - 1;
    const unsigned char values[] = {
        'T', 'F', 'T', 1, step % 51, 100 - step / 2, 3 + step / 20,
        2 + step / 30, 1 + step % 6, step % 8, 8,
    };
    memcpy(memory, values, sizeof(values));
    char message[128];
    snprintf(message, sizeof(message), "TFTM1 %s %u %u %u %u %u %u %u %u",
             nonce, sequence, (unsigned)values[4], (unsigned)values[5], (unsigned)values[6],
             (unsigned)values[7], (unsigned)values[8], (unsigned)values[9], (unsigned)values[10]);
#ifdef __ANDROID__
    __android_log_write(ANDROID_LOG_INFO, "TFTCoachFixture", message);
#else
    fprintf(stderr, "%s\n", message);
#endif
}
#endif

/* This protocol only describes and reads memory owned by this invocation. */
static int stream_owned(const char *nonce, unsigned sequence, unsigned budget)
{
    if (strlen(nonce) != 32 || strspn(nonce, "0123456789abcdef") != 32 ||
        sequence == 0 || sequence > 120 || budget == 0 || budget > 60000)
        return 2;

    long long deadline = milliseconds() + budget;
    struct itimerval watchdog = {0};
    watchdog.it_value.tv_sec = budget / 1000;
    watchdog.it_value.tv_usec = (budget % 1000) * 1000;
    if (setitimer(ITIMER_REAL, &watchdog, NULL) == -1)
        return fail("setitimer");

    long page = sysconf(_SC_PAGESIZE);
    if (page <= 0 || page > 65536)
        return fail("page size");
    size_t size = (size_t)page;
    unsigned char *arena = mmap(NULL, 5 * size, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (arena == MAP_FAILED || mprotect(arena + size, 3 * size, PROT_READ | PROT_WRITE) == -1)
        return fail("allocate");
    unsigned char *memory = arena + size;
    for (size_t i = 0; i < 3; i++) {
        memset(memory + i * size, (unsigned char)(regions[i].value + sequence - 1), size);
#ifdef TFT_OWNED_TELEMETRY
        if (i == 0)
            fixture_telemetry(memory, nonce, sequence);
#endif
        if (mprotect(memory + i * size, size, regions[i].protection) == -1)
            return fail("mprotect");
    }

    FILE *maps = fopen("/proc/self/maps", "r");
    if (maps == NULL)
        return fail("maps");
    const char *protocol = "OWNED";
#ifdef TFT_OWNED_TELEMETRY
    protocol = "OWNED-TELEMETRY";
#endif
    printf("%s %s %ld %zu %llx\n", protocol, nonce, (long)getpid(), size,
           (unsigned long long)(uintptr_t)memory);
    char line[8192];
    while (fgets(line, sizeof(line), maps)) {
        if (!strchr(line, '\n'))
            return fail("map line");
        printf("M %s", line);
    }
    if (ferror(maps) || fclose(maps) == EOF)
        return fail("read maps");
    if (puts("MAPS_END") == EOF || fflush(stdout) == EOF)
        return fail("flush maps");

    /* Test build only: revoke read access to the first self-owned page
       after inventory, so the kernel copy fails without a fatal load. */
#ifdef TFT_OWNED_TEST_REVOKE_FIRST
    if (mprotect(memory, size, PROT_NONE) == -1)
        return fail("test revoke");
#endif
    int channel[2];
    if (pipe(channel) == -1)
        return fail("pipe");
    static const char hex[] = "0123456789abcdef";
    char frame[2049];
    unsigned char block[1024];
    for (size_t offset = 0; offset < 2 * size;) {
        if (milliseconds() >= deadline)
            return 124;
        /* A failed kernel copy skips only this fixture page's unread tail.
           Never dereference a page that has lost read permission. */
        size_t length = size - offset % size;
        if (length > sizeof(block))
            length = sizeof(block);
        ssize_t copied;
        do {
            copied = write(channel[1], memory + offset, length);
        } while (copied == -1 && errno == EINTR);
        if (copied <= 0) {
            int denied = copied == -1 && (errno == EACCES || errno == EPERM);
#ifdef TFT_OWNED_TEST_REVOKE_FIRST
            /* EFAULT is known to mean revoked access in this test case. */
            if (copied == -1 && errno == EFAULT && offset < size)
                denied = 1;
#endif
            if (printf("E %zu %s\n", offset, denied ? "permission_denied" : "read_failed") < 0 ||
                fflush(stdout) == EOF)
                return fail("stream region error");
            offset += size - offset % size;
            continue;
        }
        size_t received = 0;
        while (received < (size_t)copied) {
            ssize_t n = read(channel[0], block + received, (size_t)copied - received);
            if (n == -1 && errno == EINTR)
                continue;
            if (n <= 0)
                return fail("read pipe");
            received += (size_t)n;
        }
        length = received;
        for (size_t i = 0; i < length; i++) {
            unsigned value = block[i];
            frame[2 * i] = hex[value >> 4];
            frame[2 * i + 1] = hex[value & 15];
        }
        frame[2 * length] = '\0';
        if (printf("D %zu %s\n", offset, frame) < 0 || fflush(stdout) == EOF)
            return fail("stream data");
        offset += length;
    }
    if (close(channel[0]) == -1 || close(channel[1]) == -1)
        return fail("close pipe");
    if (puts("DONE") == EOF || fflush(stdout) == EOF)
        return fail("flush data");
    return 0;
}

int main(int argc, char *argv[])
{
    if (argc == 5 && strcmp(argv[1], "--stream-owned") == 0)
        return stream_owned(argv[2], (unsigned)strtoul(argv[3], NULL, 10),
                            (unsigned)strtoul(argv[4], NULL, 10));
    if (argc != 2)
        return 2;
    long page = sysconf(_SC_PAGESIZE);
    if (page <= 0)
        return fail("page size");

    int output = open(argv[1], O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (output == -1)
        return fail("open");

    const size_t region_count = sizeof(regions) / sizeof(regions[0]);
    const size_t region_size = (size_t)page;
    const size_t buffer_size = region_count * region_size;
    unsigned char *buffer = mmap(NULL, buffer_size, PROT_READ | PROT_WRITE,
                                 MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (buffer == MAP_FAILED)
        return fail("mmap");

    for (size_t i = 0; i < region_count; i++) {
        unsigned char *memory = buffer + i * region_size;
        memset(memory, regions[i].value, region_size);
        if (mprotect(memory, region_size, regions[i].protection) == -1)
            return fail("mprotect");
    }

    for (size_t i = 0; i < region_count; i++) {
        ssize_t written;
        do {
            written = write(output, buffer + i * region_size, region_size);
        } while (written == -1 && errno == EINTR);
        const char *error = written != -1 ? "none" : errno == EFAULT ? "EFAULT" : "other";
        printf("%s %ld %zd %s\n", regions[i].name, page, written < 0 ? 0 : written, error);
    }

    if (munmap(buffer, buffer_size) == -1)
        return fail("munmap");
    if (close(output) == -1)
        return fail("close");
    return fflush(stdout) == EOF ? fail("flush") : 0;
}
