#include "policy.h"
#include <stdint.h>
#include <string.h>

static uint32_t release_number(const char *s)
{
    if (*s == '0') return 0;
    uint32_t n = 0;
    for (; *s; ++s) {
        if (*s < '0' || *s > '9') return 0;
        unsigned digit = *s - '0';
        if (n > (UINT32_MAX - digit) / 10) return 0;
        n = n * 10 + digit;
    }
    return n;
}

bool mino_candidate(const char *project, const char *version,
                    const char *running_version, bool recovery)
{
    if (strcmp(project, MINO_PROJECT)) return false;
    uint32_t next = release_number(version);
    uint32_t current = release_number(running_version);
    return next && (recovery || (current && next > current));
}
mino_action_t mino_action(bool recovery, uint32_t attempted, uint32_t offered)
{
    if (offered <= attempted) return WAIT;
    return recovery ? INSTALL_A : ENTER_RECOVERY;
}
