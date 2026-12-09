// Exercise Fable III's Win32 XLive adapter against a two-member session.
#include <windows.h>
#include <assert.h>

static FARPROC WINAPI lookup(HMODULE, LPCSTR);
static HMODULE WINAPI runtime(LPCWSTR);
#define GetProcAddress lookup
#define GetModuleHandleW runtime
#include "../plugins/Fable3/session.c"

static Member member = {11, 0, PRIVATE_SLOT};
static DWORD open_private, state, queries, calls, callbacks;
static DWORD WINAPI stub_join(HANDLE h, DWORD n, const DWORD *i, const BOOL *p, Completion *o) {
    (void)h; (void)n; (void)i; (void)p; (void)o;
    calls++;
    return 123;
}
static DWORD WINAPI stub_details(HANDLE h, DWORD *size, Details *d, Completion *o) {
    assert(h && !o && *size >= sizeof(*d) + sizeof(Member));
    queries++;
    d->state = state;
    d->open_private = open_private;
    d->count = d->returned = 1;
    d->members = (Member *)(d + 1);
    d->members[0] = member;
    return 0;
}
static DWORD WINAPI stub_xuid(DWORD i, uint64_t *id) { assert(i == 0); *id = 11; return 0; }
static HMODULE WINAPI runtime(LPCWSTR name) { (void)name; return (HMODULE)1; }
static FARPROC WINAPI lookup(HMODULE module, LPCSTR name) {
    assert(module);
    switch ((ULONG_PTR)name) {
        case 5327: return (FARPROC)stub_join;
        case 5328: return (FARPROC)stub_details;
        case 5261: return (FARPROC)stub_xuid;
        default: return NULL;
    }
}
static void WINAPI complete(ULONG_PTR low, ULONG_PTR high, Completion *o) {
    assert(!low && !high && !o->extended && !o->low && !o->high);
    assert(WaitForSingleObject(o->event, 0) == WAIT_OBJECT_0);
    callbacks++;
}
int main(void) {
    HANDLE h = (HANDLE)1;
    const DWORD index = 0;
    BOOL priv = TRUE;
    assert(join_local(h, 1, &index, &priv, NULL) == ERROR_SUCCESS);
    Completion o = {0};
    o.event = CreateEventW(NULL, TRUE, FALSE, NULL);
    assert(o.event);
    o.callback = complete;
    o.low = o.high = o.extended = 99;
    assert(join_local(h, 1, &index, &priv, &o) == ERROR_IO_PENDING);
    assert(!calls && callbacks == 1);
    CloseHandle(o.event);

    member.xuid = 22;
    assert(join_local(h, 1, &index, &priv, NULL) == 123);
    member.xuid = 11; member.index = (DWORD)-1;
    assert(join_local(h, 1, &index, &priv, NULL) == 123);
    member.index = 0; member.flags = ZOMBIE | PRIVATE_SLOT;
    assert(join_local(h, 1, &index, &priv, NULL) == 123);
    member.flags = 0;
    assert(join_local(h, 1, &index, &priv, NULL) == 123);
    member.flags = PRIVATE_SLOT; open_private = 1;
    assert(join_local(h, 1, &index, &priv, NULL) == 123);
    open_private = 0; state = SESSION_DELETED;
    assert(join_local(h, 1, &index, &priv, NULL) == 123);
    DWORD previous = queries;
    priv = FALSE;
    assert(join_local(h, 1, &index, &priv, NULL) == 123 && queries == previous);
    assert(calls == 7 && callbacks == 1);
    return 0;
}
