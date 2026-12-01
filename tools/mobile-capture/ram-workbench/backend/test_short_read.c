/* Exercise a real kernel short read using a file mapping owned by this test. */
#define _GNU_SOURCE

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/uio.h>
#include <unistd.h>

int main(void)
{
    long page_size = sysconf(_SC_PAGESIZE);
    if (page_size <= 0 || page_size > 65536)
        return EXIT_FAILURE;
    size_t page = (size_t)page_size;
    int result = EXIT_FAILURE;
    unsigned char *expected = malloc(page);
    unsigned char *observed = malloc(page * 2);
    unsigned char *mapping = MAP_FAILED;
    int fd = -1;

    if (!expected || !observed)
        goto cleanup;
    for (size_t i = 0; i < page; ++i)
        expected[i] = (unsigned char)((i * 31) ^ (i >> 5));
    memset(observed, 0xa5, page * 2);

    char path[] = "ramlab-short-read-XXXXXX";
    fd = mkstemp(path);
    if (fd < 0 || unlink(path) < 0 || write(fd, expected, page) != (ssize_t)page)
        goto cleanup;
    /* One VMA covers two pages, but only its first page is backed by the file. */
    mapping = mmap(NULL, page * 2, PROT_READ, MAP_PRIVATE, fd, 0);
    if (mapping == MAP_FAILED)
        goto cleanup;

    struct iovec local = {observed, page * 2};
    struct iovec remote = {mapping, page * 2};
    ssize_t received = process_vm_readv(getpid(), &local, 1, &remote, 1, 0);
    if (received != (ssize_t)page || memcmp(expected, observed, page) != 0) {
        fprintf(stderr, "Expected one exact page, got %zd bytes\n", received);
        goto cleanup;
    }
    for (size_t i = page; i < page * 2; ++i) {
        if (observed[i] != 0xa5) {
            fputs("Kernel modified a byte beyond the returned prefix\n", stderr);
            goto cleanup;
        }
    }

    local = (struct iovec){observed + page, page};
    remote = (struct iovec){mapping + page, page};
    ssize_t tail = process_vm_readv(getpid(), &local, 1, &remote, 1, 0);
    if (tail != -1 || errno != EFAULT) {
        fputs("Expected EFAULT at the part beyond EOF\n", stderr);
        goto cleanup;
    }
    printf("{\"requested_bytes\":%zu,\"matched_prefix_bytes\":%zu,"
           "\"missing_bytes\":%zu,\"tail_error\":\"EFAULT\"}\n", page * 2, page, page);
    result = EXIT_SUCCESS;

cleanup:
    if (mapping != MAP_FAILED)
        munmap(mapping, page * 2);
    if (fd >= 0)
        close(fd);
    free(observed);
    free(expected);
    return result;
}
