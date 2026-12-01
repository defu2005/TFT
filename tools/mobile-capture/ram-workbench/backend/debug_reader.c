/* Read only the authorized package identity and UID selected by the Lab. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/uio.h>
#include <unistd.h>

enum { MAX_REGIONS = 12000, DEFAULT_BUDGET = 256 * 1024, MAX_BUDGET = 4 * 1024 * 1024,
       BLOCK = 4096 };

struct region {
    uintptr_t start;
    uintptr_t end;
    bool readable;
};

static struct region *regions;
static size_t region_capacity;
static uid_t target_uid;

static uint32_t frame_crc(const unsigned char *bytes, size_t count)
{
    static uint32_t table[256];
    static bool ready;
    if (!ready) {
        for (unsigned n = 0; n < 256; ++n) {
            uint32_t crc = n;
            for (unsigned bit = 0; bit < 8; ++bit)
                crc = (crc >> 1) ^ ((crc & 1) ? UINT32_C(0xedb88320) : 0);
            table[n] = crc;
        }
        ready = true;
    }
    uint32_t crc = UINT32_MAX;
    for (size_t i = 0; i < count; ++i)
        crc = (crc >> 8) ^ table[(crc ^ bytes[i]) & 255];
    return ~crc;
}

static bool target_identity(int proc, const char *package, uint64_t *ticks)
{
    struct stat info;
    if (fstat(proc, &info) || info.st_uid != target_uid)
        return false;

    int fd = openat(proc, "cmdline", O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return false;
    char name[512];
    ssize_t length = read(fd, name, sizeof(name));
    close(fd);
    size_t size = strlen(package);
    if (length <= 0 || !memchr(name, '\0', (size_t)length) ||
        strncmp(name, package, size) || (name[size] != '\0' && name[size] != ':'))
        return false;

    fd = openat(proc, "stat", O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return false;
    char line[1024];
    length = read(fd, line, sizeof(line) - 1);
    close(fd);
    if (length <= 0)
        return false;
    line[length] = '\0';
    char *fields = strrchr(line, ')');
    if (!fields || fields[1] != ' ' || fields[2] == 'Z' || fields[2] == 'X')
        return false;
    fields += 2;
    for (int field = 3; field < 22; ++field) {
        fields = strchr(fields, ' ');
        if (!fields)
            return false;
        ++fields;
    }
    return sscanf(fields, "%" SCNu64, ticks) == 1 && *ticks > 0;
}

static bool same_target(int proc, const char *package, uint64_t expected)
{
    uint64_t observed;
    return target_identity(proc, package, &observed) && observed == expected;
}

#ifdef LAB_ROOT_APP_READER
static int probe_read(int proc, pid_t pid, const char *package, uint64_t ticks)
{
    int fd = openat(proc, "maps", O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return errno == EACCES || errno == EPERM ? 77 : 74;
    FILE *maps = fdopen(fd, "r");
    if (!maps) {
        close(fd);
        return 74;
    }
    char line[8192], permissions[5];
    unsigned attempted = 0;
    size_t count = 0, metadata = 0;
    uint64_t mapped = 0, readable = 0;
    int result = 74;
    while (fgets(line, sizeof(line), maps)) {
        uintptr_t start, end;
        metadata += strlen(line);
        if (++count > MAX_REGIONS || metadata > 4 * 1024 * 1024 || !strchr(line, '\n') ||
            sscanf(line, "%" SCNxPTR "-%" SCNxPTR " %4s", &start, &end, permissions) != 3 ||
            end <= start || UINT64_MAX - mapped < end - start) {
            result = 74;
            break;
        }
        mapped += end - start;
        if (permissions[0] != 'r')
            continue;
        readable += end - start;
        if (result == 0 || attempted == 32)
            continue;
        ++attempted;
        if (!same_target(proc, package, ticks)) {
            result = 75;
            break;
        }
        unsigned char byte;
        struct iovec local = {&byte, 1}, remote = {(void *)start, 1};
        ssize_t got = process_vm_readv(pid, &local, 1, &remote, 1, 0);
        int failure = errno;
        if (!same_target(proc, package, ticks))
            result = 75;
        else if (got == 1) {
            result = 0;
            continue;
        }
        else if (got < 0 && (failure == EPERM || failure == EACCES))
            result = 77;
        else if (got < 0 && failure == ENOSYS)
            result = 78;
        else
            continue;
        break;
    }
    if (ferror(maps))
        result = 74;
    fclose(maps);
    if (result == 0) {
        if (!same_target(proc, package, ticks))
            return 75;
        return printf("readable %zu %" PRIu64 " %" PRIu64 "\n", count, mapped, readable) < 0 ? 74 : 0;
    }
    return result;
}
#endif

static int capture(int proc, pid_t pid, const char *package, uint64_t expected, const char *nonce,
                   size_t budget, bool full)
{
    int fd = openat(proc, "maps", O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return errno == EACCES || errno == EPERM ? 77 : 74;
    FILE *maps = fdopen(fd, "r");
    if (!maps) {
        close(fd);
        return 74;
    }
    printf("EXTERNAL %s %d %" PRIu64 "\n", nonce, (int)pid, expected);
    char line[8192];
    size_t count = 0;
    size_t metadata_size = 0;
    uint64_t initial_maps = UINT64_C(14695981039346656037);
    while (fgets(line, sizeof(line), maps)) {
        struct region row;
        char permissions[5];
        if (count == MAX_REGIONS || !strchr(line, '\n') ||
            sscanf(line, "%" SCNxPTR "-%" SCNxPTR " %4s", &row.start, &row.end, permissions) != 3 ||
            row.end <= row.start || (count && row.start < regions[count - 1].end)) {
            fclose(maps);
            return 74;
        }
        row.readable = permissions[0] == 'r';
        if (count == region_capacity) {
            size_t capacity = region_capacity ? region_capacity * 2 : 128;
            if (capacity > MAX_REGIONS)
                capacity = MAX_REGIONS;
            struct region *grown = realloc(regions, capacity * sizeof(*regions));
            if (!grown) {
                fclose(maps);
                return 74;
            }
            regions = grown;
            region_capacity = capacity;
        }
        metadata_size += strlen(line);
        if (metadata_size > 4 * 1024 * 1024) {
            fclose(maps);
            return 74;
        }
        for (const unsigned char *byte = (unsigned char *)line; *byte; ++byte)
            initial_maps = (initial_maps ^ *byte) * UINT64_C(1099511628211);
        regions[count++] = row;
        printf("M %s", line);
    }
    bool maps_ok = !ferror(maps);
    fclose(maps);
    if (!maps_ok || !count || !same_target(proc, package, expected))
        return 75;
    puts("MAPS_END");
    fflush(stdout);

    long page = sysconf(_SC_PAGESIZE);
    if (page <= 0)
        return 74;
    size_t remaining = budget;
#ifdef LAB_ROOT_APP_READER
    enum { MAX_EINTR_RETRIES = 3 };
#endif
    for (size_t index = 0; index < count && remaining; ++index) {
        struct region row = regions[index];
#ifdef LAB_ROOT_APP_READER
        /* Try every mapping. /proc/PID/maps permissions are hints, not a read result. */
#else
        if (!row.readable)
            continue;
#endif
        printf("A %zu\n", index);
        fflush(stdout);
        for (uintptr_t address = row.start; address < row.end && remaining;) {
            if (!same_target(proc, package, expected))
                return 75;
            size_t amount = row.end - address;
            size_t to_page_end = (size_t)page - (address % (size_t)page);
            if (amount > to_page_end)
                amount = to_page_end;
            if (amount > BLOCK)
                amount = BLOCK;
            if (amount > remaining)
                amount = remaining;
            unsigned char bytes[BLOCK];
            struct iovec local = {bytes, amount};
            struct iovec remote = {(void *)address, amount};
            ssize_t got;
            int failure;
#ifdef LAB_ROOT_APP_READER
            unsigned retries = 0;
            do {
#endif
                got = process_vm_readv(pid, &local, 1, &remote, 1, 0);
                failure = errno;
                if (!same_target(proc, package, expected))
                    return 75;
#ifdef LAB_ROOT_APP_READER
            } while (got < 0 && failure == EINTR && retries++ < MAX_EINTR_RETRIES);
#endif
            if (got > 0 && (size_t)got <= amount) {
                static const char hex[] = "0123456789abcdef";
                char encoded[2 * BLOCK + 1];
                for (ssize_t n = 0; n < got; ++n) {
                    encoded[2 * n] = hex[bytes[n] >> 4];
                    encoded[2 * n + 1] = hex[bytes[n] & 15];
                }
                encoded[2 * got] = '\0';
                if (full)
                    printf("F %zu %zu %08" PRIx32 " %s\n", index, budget - remaining,
                           frame_crc(bytes, (size_t)got), encoded);
                else
                    printf("D %zu %s\n", index, encoded);
                remaining -= (size_t)got;
                address += (size_t)got;
            }
            if (got != (ssize_t)amount) {
                if (got < 0 && failure == ENOSYS)
                    return 78;
                if (got < 0 && (failure == EACCES || failure == EPERM)) {
#ifdef LAB_ROOT_APP_READER
                    printf("E %zu permission_denied\n", index);
                    fflush(stdout);
#endif
                    return 77;
                }
                if (got > 0)
                    continue;
#ifdef LAB_ROOT_APP_READER
                printf("E %zu %s\n", index, got < 0 && failure == EFAULT ? "mapping_fault" : "read_failed");
#else
                printf("E %zu read_failed\n", index);
#endif
                break;
            }
        }
        fflush(stdout);
    }
    if (!same_target(proc, package, expected))
        return 75;
    if (full) {
        fd = openat(proc, "maps", O_RDONLY | O_CLOEXEC);
        if (fd < 0)
            return 76;
        uint64_t final_maps = UINT64_C(14695981039346656037);
        size_t observed = 0;
        ssize_t got;
        while ((got = read(fd, line, sizeof(line))) > 0) {
            observed += (size_t)got;
            if (observed > metadata_size)
                break;
            for (ssize_t i = 0; i < got; ++i)
                final_maps = (final_maps ^ (unsigned char)line[i]) * UINT64_C(1099511628211);
        }
        close(fd);
        if (!same_target(proc, package, expected))
            return 75;
        if (got != 0 || observed != metadata_size || final_maps != initial_maps)
            return 76;
    }
    puts(remaining ? "DONE" : "LIMIT");
    return fflush(stdout) ? 74 : 0;
}

int main(int argc, char **argv)
{
#ifdef LAB_ROOT_APP_READER
    if (getuid() != 0 || geteuid() != 0)
        return 77;
    if (argc == 2 && !strcmp(argv[1], "--check"))
        return puts("root-app-reader-v3") < 0 ? 74 : 0;
    if (argc < 5)
        return 74;
    char *uid_end;
    unsigned long configured_uid = strtoul(argv[1], &uid_end, 10);
    if (!*argv[1] || *uid_end || configured_uid < 10000 || configured_uid > 99999)
        return 77;
    target_uid = (uid_t)configured_uid;
    ++argv;
    --argc;
#else
    if (getuid() < 10000 || getuid() != geteuid())
        return 77;
    target_uid = getuid();
    if (argc == 2 && !strcmp(argv[1], "--check"))
        return puts("debug-reader-v2") < 0 ? 74 : 0;
#endif
#ifdef LAB_ROOT_APP_READER
    if (argc != 4 && argc != 5 && argc != 7 && argc != 8)
#else
    if (argc != 4 && argc != 7 && argc != 8)
#endif
        return 74;
    char *tail;
    long pid = strtol(argv[2], &tail, 10);
    if (!*argv[2] || *tail || pid < 1 || pid > 4194304 || pid == getpid())
        return 74;
    char path[64];
    snprintf(path, sizeof(path), "/proc/%ld", pid);
    int proc = open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (proc < 0)
        return errno == EACCES || errno == EPERM ? 77 : 75;
    uint64_t ticks;
    if (!target_identity(proc, argv[3], &ticks))
        return 77;
    if (argc == 4 && !strcmp(argv[1], "--identify"))
        return printf("%" PRIu64 "\n", ticks) < 0 ? 74 : 0;
#ifdef LAB_ROOT_APP_READER
    if (argc == 5 && !strcmp(argv[1], "--probe")) {
        uint64_t expected = strtoull(argv[4], &tail, 10);
        if (*tail || expected != ticks)
            return 75;
        alarm(3);
        int result = probe_read(proc, (pid_t)pid, argv[3], ticks);
        close(proc);
        return result;
    }
#endif
    bool full = false;
#ifdef LAB_ROOT_APP_READER
    full = argc == 8 && !strcmp(argv[1], "--capture-full");
#endif
    if ((argc != 7 && argc != 8) || (!full && strcmp(argv[1], "--capture")) || strlen(argv[5]) != 32 ||
        strspn(argv[5], "0123456789abcdef") != 32)
        return 74;
    uint64_t expected = strtoull(argv[4], &tail, 10);
    if (*tail || expected != ticks)
        return 75;
    size_t budget = DEFAULT_BUDGET;
    if (argc == 8) {
        errno = 0;
        unsigned long long value = strtoull(argv[6], &tail, 10);
        uint64_t cap = full ? UINT64_C(1073741824) : MAX_BUDGET;
        if (!*argv[6] || *tail || errno || value < DEFAULT_BUDGET || value > cap || value > SIZE_MAX)
            return 74;
        budget = (size_t)value;
    }
    const char *deadline = argv[argc - 1];
    long ms = strtol(deadline, &tail, 10);
    if (*tail || ms < 1 || ms > 60000)
        return 74;
    struct itimerval timer = {.it_value = {ms / 1000, (ms % 1000) * 1000}};
    if (setitimer(ITIMER_REAL, &timer, NULL))
        return 74;
    int result = capture(proc, (pid_t)pid, argv[3], expected, argv[5], budget, full);
    free(regions);
    close(proc);
    return result;
}
