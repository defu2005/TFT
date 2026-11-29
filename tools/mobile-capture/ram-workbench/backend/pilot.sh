#!/system/bin/sh
set -eu

buffer_size=65536
if [ "$1" = catalog ]; then
    printf '%s\n' 'header 0 8' 'payload 8 65528' "full 0 $buffer_size"
    exit
fi

started=$(date +%s%N)
LC_ALL=C awk -v count="$1" -v offset="$2" -v size="$3" -v capacity="$buffer_size" '
BEGIN {
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    for (i = 0; i < count; i++) {
        pivot = i % length(alphabet)
        pattern = substr(alphabet, pivot + 1) substr(alphabet, 1, pivot)
        region = pattern
        while (length(region) < capacity - 8) region = region region
        region = sprintf("%08d", i) substr(region, 1, capacity - 8)
        printf "%s", substr(region, offset + 1, size)
        if (fflush() != 0) exit 1
    }
}' > "$4"
finished=$(date +%s%N)
printf '%s %s\n' "$started" "$finished"
sha256sum "$4"
