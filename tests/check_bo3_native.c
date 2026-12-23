// cc -std=c11 tests/check_bo3_native.c -o check_bo3_native
#include <assert.h>
#include "../plugins/BO3/lan/native_routes.h"

int main(void)
{
    PdPlayer pair[2] = {0};
    uint8_t info[32] = {1};
    PdRoute local[] = {{0, 0, 0, 2, 0}, {0, 1, 0, 2, 1}};
    const PdRoute remote = {42, 42, 0, 3, 1};
    assert(!pd_remember(pair, 11, &remote));
    assert(pd_remember(pair, 10, local));
    assert(!pd_remember(pair, 10, local + 1));
    assert(pd_remember(pair, 11, local + 1));
    assert(!pd_remember(pair, 12, local + 1));
    assert(!pd_remember(pair, 11, &(PdRoute){0, 0, 0, 2, 1}));
    assert(!pd_remember(pair, 12, &(PdRoute){0, 2, 0, 2, 2}));
    assert(!pd_remember(pair, 12, &(PdRoute){0, 2, 0, 2, -1}));
    memcpy(info + 4, &remote, sizeof(remote));
    assert(!pd_restore(pair, 10, info));
    assert(!pd_restore(pair + 1, 12, info));
    info[0] = 0;
    assert(!pd_restore(pair + 1, 11, info));
    assert(!memcmp(info + 4, &remote, sizeof(remote)));
    info[0] = 1;
    for (int i = 0; i < 2; ++i) {
        PdRoute bad = remote;
        bad.slot = i;
        assert(pd_remember(pair, 10+i, &bad));
        memcpy(info + 4, &bad, sizeof(bad));
        info[20] = 9;
        assert(pd_restore(pair+i, 10+i, info));
        assert(!memcmp(info + 4, local+i, sizeof(bad)));
        assert(!pd_restore(pair+i, 10+i, info));
        assert(info[0] == 1 && info[20] == 9);
    }
}
