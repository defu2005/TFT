/* This fixture allocates and reads only its own pages. */
#define _GNU_SOURCE
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/uio.h>
#include <unistd.h>

static int read_page(unsigned char *address, unsigned char *output, size_t page)
{
    struct iovec remote = {address, page};
    struct iovec local = {output, page};
    ssize_t result = process_vm_readv(getpid(), &local, 1, &remote, 1, 0);
    if (result < 0 && errno == EFAULT)
        return 0;
    return result == (ssize_t)page ? 1 : -1;
}

static unsigned char previous[6][65536];
static unsigned char valid[6];

static int sample(int delta, unsigned stage, unsigned char *arena, size_t page, const char *layout)
{
    unsigned char data[65536];
    printf("%u %zu %s\n", stage, page, layout);
    for (size_t index = 0; layout[index]; ++index) {
        int read = read_page(arena + page * index, data, page);
        if (layout[index] == '-' || layout[index] == 'x') {
            if (read != 0)
                return -1;
            valid[index] = 0;
            puts("-");
            continue;
        }
        if (read != 1)
            return -1;
        if (delta && valid[index] && memcmp(previous[index], data, page) == 0) {
            puts("=");
            continue;
        }
        memcpy(previous[index], data, page);
        valid[index] = 1;
        for (size_t offset = 0; offset < page; ++offset)
            printf("%02x", (unsigned)data[offset]);
        puts("");
    }
    return 0;
}

int main(int argc, char **argv)
{
    int delta = argc == 2 && strcmp(argv[1], "--delta") == 0;
    if (argc != 1 && !delta)
        return 1;
    long value = sysconf(_SC_PAGESIZE);
    if (value <= 0 || value > 65536)
        return 1;
    size_t page = (size_t)value;
    unsigned char *arena = mmap(NULL, 6 * page, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (arena == MAP_FAILED)
        return 1;
    if (mprotect(arena, page, PROT_READ | PROT_WRITE) ||
        mprotect(arena + 3 * page, page, PROT_READ | PROT_WRITE))
        return 1;
    memset(arena, 'A', page);
    memset(arena + 3 * page, 'D', page);
    if (sample(delta, 1, arena, page, "wxxwxx"))
        return 1;
    if (mprotect(arena + page, page, PROT_READ | PROT_WRITE) ||
        mprotect(arena + 4 * page, page, PROT_READ | PROT_WRITE))
        return 1;
    memset(arena + page, 'B', page);
    memset(arena + 4 * page, 'E', page);
    if (mprotect(arena + 3 * page, page, PROT_READ) || sample(delta, 2, arena, page, "wwxrwx"))
        return 1;
    if (munmap(arena + page, page) || munmap(arena + 4 * page, page) ||
        mprotect(arena + 3 * page, page, PROT_NONE))
        return 1;
    if (sample(delta, 3, arena, page, "w-xx-x"))
        return 1;
    return munmap(arena, 6 * page) != 0;
}
