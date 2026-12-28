#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <string.h>

static int form_hex(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

// Reads one field of an application/x-www-form-urlencoded body and decodes it.
// Fails on a missing field, a value too long for out, a broken escape or %00.
static bool form_value(const char *body, const char *key, char *out, size_t out_size) {
    size_t key_length = strlen(key);
    const char *field = body;
    while (strncmp(field, key, key_length) != 0 || field[key_length] != '=') {
        field = strchr(field, '&');
        if (!field) return false;
        ++field;
    }
    size_t written = 0;
    for (const char *p = field + key_length + 1; *p && *p != '&'; ++p) {
        char c = *p == '+' ? ' ' : *p;
        if (*p == '%') {
            int high = form_hex(p[1]);
            int low = high < 0 ? -1 : form_hex(p[2]);
            if (low < 0 || (high == 0 && low == 0)) return false;
            c = (char)(high * 16 + low);
            p += 2;
        }
        if (written + 1 >= out_size) return false;
        out[written++] = c;
    }
    out[written] = '\0';
    return true;
}
