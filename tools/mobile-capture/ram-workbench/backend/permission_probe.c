/* Snapshot three pages allocated by this process using the kernel's write path. */
#define _DEFAULT_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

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

int main(int argc, char *argv[])
{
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
