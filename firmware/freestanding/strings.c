// SPDX-License-Identifier: MIT
#include "string.h"
#include <stdint.h>
void *memchr(const void *start, int value, size_t n) {
    const uint8_t *p = start;
    for (size_t i = 0; i < n; i++)
        if (p[i] == (uint8_t)value)
            return (void *)(p + i);
    return NULL;
}
int memcmp(const void *left, const void *right, size_t n) {
    const uint8_t *a = left, *b = right;
    for (size_t i = 0; i < n; i++)
        if (a[i] != b[i])
            return (int)a[i] - (int)b[i];
    return 0;
}
void *memcpy(void *dst, const void *src, size_t n) {
    uint8_t *d = dst;
    const uint8_t *s = src;
    for (size_t i = 0; i < n; i++)
        d[i] = s[i];
    return dst;
}
void *memmove(void *dst, const void *src, size_t n) {
    if ((uintptr_t)dst <= (uintptr_t)src)
        return memcpy(dst, src, n);
    uint8_t *d = dst;
    const uint8_t *s = src;
    while (n) {
        --n;
        d[n] = s[n];
    }
    return dst;
}
size_t strnlen(const char *s, size_t n) {
    size_t i = 0;
    while (i < n && s[i])
        ++i;
    return i;
}
size_t strlen(const char *s) {
    return strnlen(s, SIZE_MAX);
}
char *strrchr(const char *s, int c) {
    const char *last = NULL;
    do {
        if (*s == (char)c)
            last = s;
    } while (*s++);
    return (char *)last;
}
