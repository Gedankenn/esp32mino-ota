#include "stream.h"

bool mino_stream(const mino_io *io, void *ctx, size_t length, size_t capacity)
{
    // RSA V2: image padded to a sector boundary + a whole signature sector.
    if (length < 8192 || length > capacity || length % 4096) return false;
    unsigned char block[2048];
    bool started = false;
    while (length) {
        size_t used = 0;
        while (used < sizeof(block)) {
            size_t room = sizeof(block) - used;
            int got = io->receive(ctx, block + used, room);
            if (got <= 0 || (size_t)got > room) goto failure;
            used += (size_t)got;
        }
        if (!started) {
            if (!io->begin(ctx, block, used)) return false;
            started = true;
        }
        if (!io->store(ctx, block, used)) goto failure;
        length -= used;
    }
    return io->finish(ctx) && io->select_slot(ctx);

failure:
    if (started) io->cancel(ctx);
    return false;
}
