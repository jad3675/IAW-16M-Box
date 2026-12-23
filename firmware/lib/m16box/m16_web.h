// The small parts of the wifi page's server that can be tested without one: what a request's
// headers say, and commands written as hex.
#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

namespace m16 {
namespace web {

struct Head {
    uint32_t length = 0;
    bool asked = false;        // X-16M: 1. Another web page cannot send this without permission the box never gives.
    void line(const char* s) {
        if (strncasecmp(s, "content-length:", 15) == 0) {
            char* end;
            unsigned long n = strtoul(s + 15, &end, 10);
            length = *end == 0 && n < 0x7FFFFFFFul ? uint32_t(n) : 0;
        } else if (strncasecmp(s, "x-16m:", 6) == 0) {
            s += 6;
            while (*s == ' ') s++;
            asked = strcmp(s, "1") == 0;
        }
    }
};

inline int digit(char c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'A' && c <= 'F' ? c - 'A' + 10 : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1; }

/** Hex to bytes. The number of bytes, or 0 if any of it is not hex, it is empty, or it does not fit. */
inline uint8_t unhex(const char* s, size_t len, uint8_t* out, uint8_t cap) {
    if (len == 0 || len % 2 != 0 || len / 2 > cap) return 0;
    for (size_t i = 0; i < len; i += 2) {
        int h = digit(s[i]), l = digit(s[i + 1]);
        if (h < 0 || l < 0) return 0;
        out[i / 2] = uint8_t(h << 4 | l);
    }
    return uint8_t(len / 2);
}

inline size_t hex(const uint8_t* b, uint8_t n, char* out) {
    static const char D[] = "0123456789ABCDEF";
    for (uint8_t i = 0; i < n; i++) { out[2 * i] = D[b[i] >> 4]; out[2 * i + 1] = D[b[i] & 15]; }
    return size_t(n) * 2;
}

}  // namespace web
}  // namespace m16
