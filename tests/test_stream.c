#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "stream.h"

typedef struct {
    size_t left, written;
    bool fail_write;
    char events[16];
} fixture;

static int receive(void *ctx, void *buf, size_t size)
{
    fixture *f = ctx;
    if (!f->left) return -1;
    if (size > 377) size = 377; // split the header and payload
    if (size > f->left) size = f->left;
    memset(buf, 0x5a, size);
    f->left -= size;
    return (int)size;
}

static bool begin(void *ctx, const void *head, size_t len)
{
    fixture *f = ctx;
    assert(len >= 512 && ((const unsigned char *)head)[511] == 0x5a);
    strcat(f->events, "B");
    return true;
}

static bool store(void *ctx, const void *buf, size_t size)
{
    fixture *f = ctx;
    assert(((const unsigned char *)buf)[size-1] == 0x5a);
    f->written += size;
    return !f->fail_write;
}

static void cancel(void *ctx) { strcat(((fixture *)ctx)->events, "X"); }
static bool finish(void *ctx) { strcat(((fixture *)ctx)->events, "F"); return true; }
static bool invalid(void *ctx) { strcat(((fixture *)ctx)->events, "F"); return false; }
static bool select_slot(void *ctx) { strcat(((fixture *)ctx)->events, "S"); return true; }
static bool failed_selection(void *ctx) { strcat(((fixture *)ctx)->events, "S"); return false; }
static bool reject_header(void *ctx, const void *head, size_t len)
{
    assert(head && len >= 512);
    strcat(((fixture *)ctx)->events, "R");
    return false;
}

int main(void)
{
    mino_io io = { receive, begin, store, cancel, finish, select_slot };
    fixture f = { .left = 8192 };
    assert(!mino_stream(&io, &f, 0, 8192));
    assert(!mino_stream(&io, &f, 8193, 8192));
    assert(!mino_stream(&io, &f, 8191, 8192));
    assert(f.left == 8192 && !*f.events);
    assert(mino_stream(&io, &f, 8192, 8192));
    assert(!strcmp(f.events, "BFS") && f.written == 8192 && !f.left);
    f = (fixture){ .left = 4095 };
    assert(!mino_stream(&io, &f, 8192, 8192));
    assert(!strcmp(f.events, "BX"));
    f = (fixture){ .left = 8192, .fail_write = true };
    assert(!mino_stream(&io, &f, 8192, 8192));
    assert(!strcmp(f.events, "BX"));
    io.finish = invalid;
    f = (fixture){ .left = 8192 };
    assert(!mino_stream(&io, &f, 8192, 8192));
    assert(!strcmp(f.events, "BF"));
    io.finish = finish;
    io.select_slot = failed_selection;
    f = (fixture){ .left = 8192 };
    assert(!mino_stream(&io, &f, 8192, 8192));
    assert(!strcmp(f.events, "BFS"));
    io.begin = reject_header;
    f = (fixture){ .left = 8192 };
    assert(!mino_stream(&io, &f, 8192, 8192));
    assert(!strcmp(f.events, "R") && !f.written);
    puts("stream: OK");
}
