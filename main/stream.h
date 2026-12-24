#pragma once
#include <stdbool.h>
#include <stddef.h>

typedef struct {
    int (*receive)(void *, void *, size_t);
    bool (*begin)(void *, const void *, size_t);
    bool (*store)(void *, const void *, size_t);
    void (*cancel)(void *);
    bool (*finish)(void *); // consumes handle, even on verification failure
    bool (*select_slot)(void *);
} mino_io;

bool mino_stream(const mino_io *io, void *ctx, size_t length, size_t capacity);
