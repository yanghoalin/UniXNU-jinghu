// SPDX-License-Identifier: MIT
#pragma once
#include <stddef.h>
void *memchr(const void *start, int value, size_t n);
int memcmp(const void *left, const void *right, size_t n);
void *memcpy(void *dst, const void *src, size_t n);
void *memmove(void *dst, const void *src, size_t n);
size_t strlen(const char *s);
size_t strnlen(const char *s, size_t n);
char *strrchr(const char *s, int c);
