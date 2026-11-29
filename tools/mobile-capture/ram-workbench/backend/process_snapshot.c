/* Read one bounded process range using the operating system's normal permissions.
 * Successful bytes are packed in output order; JSON segments preserve every gap.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <sys/uio.h>
#include <time.h>
#include <unistd.h>

#define MAX_BYTES (UINT64_C(64) * 1024 * 1024)
#define MAX_SECONDS 15.0

struct segment {
    uint64_t address, requested, bytes, file_offset;
    const char *error;
    int error_number;
};

static int decimal(const char *text, uint64_t *value)
{
    if (!text || !*text)
        return -1;
    for (const char *p = text; *p; p++)
        if (*p < '0' || *p > '9')
            return -1;
    errno = 0;
    char *end;
    unsigned long long number = strtoull(text, &end, 10);
    if (errno || *end)
        return -1;
    *value = (uint64_t)number;
    return 0;
}

static int hexadecimal(const char *text, uint64_t *value)
{
    if (!text || text[0] != '0' || text[1] != 'x' || !text[2])
        return -1;
    for (const char *p = text + 2; *p; p++)
        if (!((*p >= '0' && *p <= '9') || (*p >= 'a' && *p <= 'f') || (*p >= 'A' && *p <= 'F')))
            return -1;
    errno = 0;
    char *end;
    unsigned long long number = strtoull(text + 2, &end, 16);
    if (errno || *end)
        return -1;
    *value = (uint64_t)number;
    return 0;
}

/* Field 22 follows the final ')' because comm itself can contain parentheses. */
static int start_time(pid_t pid, uint64_t *ticks)
{
    char path[64], buffer[8192];
    snprintf(path, sizeof(path), "/proc/%ld/stat", (long)pid);
    int input = open(path, O_RDONLY | O_CLOEXEC);
    if (input < 0)
        return -1;
    ssize_t count;
    do {
        count = read(input, buffer, sizeof(buffer) - 1);
    } while (count < 0 && errno == EINTR);
    int saved = errno;
    close(input);
    if (count <= 0) {
        errno = count < 0 ? saved : ESRCH;
        return -1;
    }
    buffer[count] = '\0';
    char *closing = strrchr(buffer, ')');
    if (!closing) {
        errno = EINVAL;
        return -1;
    }
    char *cursor = NULL;
    char *field = strtok_r(closing + 1, " \t\r\n", &cursor);
    for (int number = 3; field && number < 22; number++)
        field = strtok_r(NULL, " \t\r\n", &cursor);
    if (!field || decimal(field, ticks)) {
        errno = EINVAL;
        return -1;
    }
    return 0;
}

static double monotonic_seconds(void)
{
    struct timespec value;
    if (clock_gettime(CLOCK_MONOTONIC, &value) < 0)
        return -1.0;
    return (double)value.tv_sec + (double)value.tv_nsec / 1e9;
}

static const char *read_error(int number)
{
    switch (number) {
    case EPERM: return "EPERM";
    case EACCES: return "EACCES";
    case ESRCH: return "ESRCH";
    case EFAULT: return "EFAULT";
    case EINVAL: return "EINVAL";
    case ENOSYS: return "ENOSYS";
    case ENOMEM: return "ENOMEM";
    case EIO: return "EIO";
    case EINTR: return "EINTR";
    default: return "READ_ERROR";
    }
}

static void add_segment(struct segment *rows, size_t *count, uint64_t address,
                        uint64_t requested, uint64_t bytes, uint64_t file_offset,
                        const char *error, int error_number)
{
    if (*count) {
        struct segment *last = &rows[*count - 1];
        bool both_complete = last->bytes == last->requested && bytes == requested;
        bool both_missing = last->bytes == 0 && bytes == 0;
        bool same_error = (!last->error && !error) ||
                          (last->error && error && strcmp(last->error, error) == 0);
        if ((both_complete || both_missing) && same_error && last->error_number == error_number &&
            last->address + last->requested == address && last->file_offset + last->bytes == file_offset) {
            last->requested += requested;
            last->bytes += bytes;
            return;
        }
    }
    rows[*count] = (struct segment){address, requested, bytes, file_offset, error, error_number};
    (*count)++;
}

static size_t write_all(int output, const unsigned char *buffer, size_t length, int *error)
{
    size_t completed = 0;
    while (completed < length) {
        ssize_t count = write(output, buffer + completed, length - completed);
        if (count < 0 && errno == EINTR)
            continue;
        if (count <= 0) {
            *error = count < 0 ? errno : EIO;
            break;
        }
        completed += (size_t)count;
    }
    return completed;
}

static void print_nullable_string(const char *text)
{
    /* Only fixed program constants reach this function, never process contents. */
    if (text)
        printf("\"%s\"", text);
    else
        fputs("null", stdout);
}

int main(int argc, char *argv[])
{
    uint64_t pid_value, expected, address, length;
    if (argc != 6 || decimal(argv[1], &pid_value) || pid_value < 1 || pid_value > 4194304 ||
        decimal(argv[2], &expected) || hexadecimal(argv[3], &address) || decimal(argv[4], &length) ||
        length < 1 || length > MAX_BYTES || address > UINTPTR_MAX || length > UINTPTR_MAX - address) {
        fputs("usage: process-snapshot PID START_TIME_TICKS ADDRESS_HEX LENGTH OUTPUT (1..64 MiB)\n", stderr);
        return 2;
    }
    long page_value = sysconf(_SC_PAGESIZE);
    double started = monotonic_seconds();
    if (page_value <= 0 || (uint64_t)page_value > MAX_BYTES || started < 0) {
        fputs("cannot determine page size or monotonic clock\n", stderr);
        return 1;
    }
    uint64_t page = (uint64_t)page_value;
    size_t capacity = (size_t)(length / page + 4);
    struct segment *rows = calloc(capacity, sizeof(*rows));
    unsigned char *buffer = malloc((size_t)(page < length ? page : length));
    if (!rows || !buffer) {
        free(rows);
        free(buffer);
        fputs("cannot allocate bounded capture buffers\n", stderr);
        return 1;
    }
    int output = open(argv[5], O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (output < 0) {
        perror("snapshot output");
        free(rows);
        free(buffer);
        return 1;
    }

    pid_t pid = (pid_t)pid_value;
    uint64_t before = 0, after = 0, total = 0, position = 0;
    size_t count = 0;
    bool before_ok = start_time(pid, &before) == 0;
    const char *error = NULL;
    int error_number = 0;
    if (!before_ok || before != expected) {
        error = before_ok ? "IDENTITY_MISMATCH" : "IDENTITY_UNAVAILABLE";
        error_number = before_ok ? 0 : errno;
        add_segment(rows, &count, address, length, 0, 0, error, error_number);
        position = length;
    }

    while (position < length) {
        if (monotonic_seconds() - started >= MAX_SECONDS) {
            error = "TIME_LIMIT";
            error_number = 0;
            add_segment(rows, &count, address + position, length - position, 0, total, error, 0);
            break;
        }
        size_t requested = (size_t)(page - (address + position) % page);
        if ((uint64_t)requested > length - position)
            requested = (size_t)(length - position);
        struct iovec local = {buffer, requested};
        struct iovec remote = {(void *)(uintptr_t)(address + position), requested};
        ssize_t amount;
        do {
            amount = process_vm_readv(pid, &local, 1, &remote, 1, 0);
        } while (amount < 0 && errno == EINTR && monotonic_seconds() - started < MAX_SECONDS);
        if (amount < 0) {
            int failure = errno;
            error = read_error(failure);
            error_number = failure;
            if (failure != EFAULT) {
                add_segment(rows, &count, address + position, length - position, 0, total, error, failure);
                break;
            }
            add_segment(rows, &count, address + position, requested, 0, total, error, failure);
        } else {
            int writing_error = 0;
            size_t written = write_all(output, buffer, (size_t)amount, &writing_error);
            const char *segment_error = writing_error ? "WRITE_ERROR" :
                                        (size_t)amount == requested ? NULL : "SHORT_READ";
            if (segment_error) {
                error = segment_error;
                error_number = writing_error;
            }
            add_segment(rows, &count, address + position, requested, written, total, segment_error, writing_error);
            total += written;
            if (writing_error) {
                position += requested;
                if (position < length)
                    add_segment(rows, &count, address + position, length - position, 0, total, "WRITE_ERROR", writing_error);
                break;
            }
        }
        position += requested;
    }

    bool after_ok = start_time(pid, &after) == 0;
    bool identity_verified = before_ok && after_ok && before == expected && after == expected;
    if (before_ok && before == expected && (!after_ok || after != expected)) {
        error = after_ok ? "IDENTITY_CHANGED" : "IDENTITY_UNAVAILABLE";
        error_number = after_ok ? 0 : errno;
    }
    if (close(output) < 0) {
        error = "WRITE_ERROR";
        error_number = errno;
    }
    const char *status = !identity_verified || (total == length && error) ? "failed" :
                         total == length && !error ? "complete" : total ? "partial" : "failed";
    printf("{\"format_version\":1,\"reader\":\"process_vm_readv\",\"pid\":%ld,", (long)pid);
    printf("\"start_time_ticks\":\"%" PRIu64 "\",\"address\":\"0x%" PRIx64 "\",", expected, address);
    printf("\"requested_bytes\":%" PRIu64 ",\"bytes\":%" PRIu64 ",\"missing_bytes\":%" PRIu64 ",", length, total, length - total);
    printf("\"status\":\"%s\",\"non_atomic\":true,\"identity_before\":", status);
    if (before_ok) printf("\"%" PRIu64 "\"", before); else fputs("null", stdout);
    fputs(",\"identity_after\":", stdout);
    if (after_ok) printf("\"%" PRIu64 "\"", after); else fputs("null", stdout);
    printf(",\"identity_verified\":%s,\"error\":", identity_verified ? "true" : "false");
    print_nullable_string(error);
    printf(",\"errno\":%d,\"segments\":[", error_number);
    for (size_t index = 0; index < count; index++) {
        struct segment *row = &rows[index];
        if (index) fputc(',', stdout);
        printf("{\"address\":\"0x%" PRIx64 "\",\"requested_bytes\":%" PRIu64 ",\"bytes\":%" PRIu64 ",\"file_offset\":%" PRIu64 ",\"error\":",
               row->address, row->requested, row->bytes, row->file_offset);
        print_nullable_string(row->error);
        printf(",\"errno\":%d}", row->error_number);
    }
    fputs("]}\n", stdout);
    free(rows);
    free(buffer);
    return fflush(stdout) == EOF ? 1 : 0;
}
