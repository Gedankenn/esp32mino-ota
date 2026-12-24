#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include "policy.h"

int main(void)
{
    assert(mino_candidate("mino-app-v2", "2", "1", false));
    assert(mino_candidate("mino-app-v2", "10", "9", false));
    assert(!mino_candidate("mino-app-v2", "2", "2", false));
    assert(!mino_candidate("mino-app-v2", "2", "10", false));
    assert(mino_candidate("mino-app-v2", "1", "10", true));
    assert(!mino_candidate("other", "3", "1", true));
    assert(!mino_candidate("mino-app-v20", "3", "1", false));
    const char *bad[] = {"0", "", "-1", " 2", "01", "2.0", "4294967296", "18446744073709551616"};
    for (unsigned i = 0; i < sizeof(bad)/sizeof(*bad); ++i)
        assert(!mino_candidate("mino-app-v2", bad[i], "1", true));
    assert(mino_candidate("mino-app-v2", "4294967295", "1", false));
    assert(!mino_candidate("mino-app-v2", "2", "bad", false));
    assert(!mino_candidate("mino-recovery-v2", "3", "1", true));
    assert(mino_action(false, 7, 8) == ENTER_RECOVERY);
    assert(mino_action(true, 7, 8) == INSTALL_A);
    assert(mino_action(true, 8, 8) == WAIT);
    assert(mino_action(true, 8, 7) == WAIT);
    assert(mino_action(false, 0, 0) == WAIT);
    puts("policy: OK");
}