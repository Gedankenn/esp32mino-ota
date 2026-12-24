#pragma once
#include <stdbool.h>

#include <stdint.h>
#define MINO_PROJECT "mino-app-v2"
typedef enum { WAIT, ENTER_RECOVERY, INSTALL_A } mino_action_t;
mino_action_t mino_action(bool recovery, uint32_t attempted, uint32_t offered);

bool mino_candidate(const char *project, const char *version,
                    const char *running_version, bool recovery);