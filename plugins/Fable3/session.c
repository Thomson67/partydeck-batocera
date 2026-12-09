// Fable III Patch 2 / XLiveLessNess 2.5.1. All other game imports forward to xlive.
#include <windows.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

typedef struct {
    uint64_t xuid;
    DWORD index, flags;
} Member;

typedef struct {
    DWORD host, game_type, game_mode, flags;
    DWORD max_public, max_private, open_public, open_private;
    DWORD count, returned, state;
    uint64_t nonce;
    BYTE session_info[60], arbitration_id[8];
    Member *members;
} Details;

typedef struct Completion Completion;
struct Completion {
    ULONG_PTR low, high, context;
    HANDLE event;
    void (WINAPI *callback)(ULONG_PTR, ULONG_PTR, Completion *);
    ULONG_PTR *caller_context;
    ULONG_PTR extended;
};

_Static_assert(sizeof(Details) == 128 && offsetof(Details, members) == 124, "Win32 XSESSION_LOCAL_DETAILS");
_Static_assert(sizeof(Member) == 16 && sizeof(Completion) == 28, "Win32 XLive ABI");

typedef DWORD (WINAPI *Join)(HANDLE, DWORD, const DWORD *, const BOOL *, Completion *);
typedef DWORD (WINAPI *Query)(HANDLE, DWORD *, Details *, Completion *);
typedef DWORD (WINAPI *GetXuid)(DWORD, uint64_t *);

enum { PRIVATE_SLOT = 1, ZOMBIE = 2, SESSION_DELETED = 4 };

static BOOL already_joined(HANDLE session, DWORD index, Query query, GetXuid get_xuid) {
    struct { Details details; Member slots[4]; } snapshot = {0};
    Details *d = &snapshot.details;
    DWORD bytes = sizeof snapshot;
    uint64_t xuid = 0;
    if (query(session, &bytes, d, NULL) || d->state >= SESSION_DELETED || d->open_private ||
        get_xuid(index, &xuid) || !xuid || d->returned > 4 || d->members != snapshot.slots) return FALSE;

    for (DWORD i = 0; i < d->returned; i++) {
        const Member *m = &d->members[i];
        if (m->xuid == xuid && m->index == index && (m->flags & (PRIVATE_SLOT | ZOMBIE)) == PRIVATE_SLOT) {
            fprintf(stderr, "PartyDeck Fable III: reused local player's private session slot.\n");
            return TRUE;
        }
    }
    fprintf(stderr, "PartyDeck Fable III: no matching active local private slot "
                    "(members=%lu, free public=%lu).\n", d->count, d->open_public);
    return FALSE;
}

DWORD WINAPI join_local(HANDLE session, DWORD count, const DWORD *indices,
                        const BOOL *private_slots, Completion *pending) {
    HMODULE xl = GetModuleHandleW(L"xlive.dll");
    Join join = (Join)GetProcAddress(xl, MAKEINTRESOURCEA(5327));
    Query query = (Query)GetProcAddress(xl, MAKEINTRESOURCEA(5328));
    GetXuid get_xuid = (GetXuid)GetProcAddress(xl, MAKEINTRESOURCEA(5261));
    if (!join) return ERROR_PROC_NOT_FOUND;
    if (!session || count != 1 || !indices || *indices != 0 || !private_slots || !*private_slots ||
        !query || !get_xuid || !already_joined(session, *indices, query, get_xuid))
        return join(session, count, indices, private_slots, pending);

    // Mirror 2.5.1's immediate XOVERLAPPED event and callback completion.
    if (!pending) return ERROR_SUCCESS;
    void (WINAPI *callback)(ULONG_PTR, ULONG_PTR, Completion *) = pending->callback;
    pending->low = pending->high = pending->extended = ERROR_SUCCESS;
    if (pending->event) SetEvent(pending->event);
    if (callback) callback(ERROR_SUCCESS, 0, pending);
    return ERROR_IO_PENDING;
}
