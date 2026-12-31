#pragma once
#include <cstddef>
#include <cstring>
inline int mbedtls_base64_decode(
    unsigned char* out, size_t size, size_t* used, const unsigned char* in, size_t length) {
    static const char letters[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    unsigned value = 0;
    int bits = 0;
    *used = 0;
    if (length % 4) return -1;
    while (length && in[length - 1] == '=') --length;
    for (size_t i = 0; i < length; ++i) {
        const char* letter = in[i] ? strchr(letters, in[i]) : nullptr;
        if (!letter) return -1;
        value = value << 6 | (unsigned)(letter - letters);
        if ((bits += 6) >= 8) {
            if (*used == size) return -2;
            out[(*used)++] = value >> (bits -= 8) & 0xFF;
        }
    }
    return 0;
}
