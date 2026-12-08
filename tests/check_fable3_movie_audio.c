// Win32 regression test using two player contexts and a stand-in Bink decoder.
// Build with i686-w64-mingw32-clang tests/check_fable3_movie_audio.c -o check.exe.
#include "../plugins/Fable3/movie-audio.c"
#include <assert.h>

static int sound_changes, last_sound;
static Playback slots[SLOTS];
static Movie contexts[2][SLOTS];

static int WINAPI frame(void *movie) { (void)movie; return 7; }
static int WINAPI sound(void *movie, int value) { assert(movie != NULL); last_sound = value; sound_changes++; return value; }
static int WINAPI pause_stub(void *movie, int value) { (void)movie; return value; }
static void WINAPI close_stub(void *movie) { (void)movie; }
static void *WINAPI open_stub(const char *src, DWORD flags) { (void)flags; return (void *)src; }
static BOOL CALLBACK test_init(INIT_ONCE *init, void *arg, void **context) {
    (void)init; (void)arg; (void)context;
    open_movie = open_stub; close_movie = close_stub; pause_movie = pause_stub;
    decode_frame = frame; set_sound = sound; shared = slots;
    return TRUE;
}

static void switch_player(void) {
    memcpy(contexts[!first_player], movies, sizeof movies);
    first_player = !first_player;
    memcpy(movies, contexts[!first_player], sizeof movies);
}

int main(void) {
    unsigned char a[128] = "BIKi", b[128];
    a[4] = sizeof a - 8;
    a[40] = 1;
    memcpy(b, a, sizeof a);
    b[80] = 20; // same dimensions and duration, different movie
    first_player = TRUE;
    assert(InitOnceExecuteOnce(&once, test_init, NULL, NULL));
    switch_player();
    void *guest = movie_open((char *)a, 0x04000000);
    assert(movie_frame(guest) == 7 && sound_changes == 0);
    switch_player();
    void *host = movie_open((char *)b, 0x04000000);
    movie_frame(host);
    switch_player(); movie_frame(guest); assert(sound_changes == 0);
    switch_player(); movie_close(host);
    host = movie_open((char *)a, 0x04000000); movie_frame(host);
    switch_player(); movie_frame(guest); assert(sound_changes == 1 && last_sound == 0);
    movie_frame(guest); assert(sound_changes == 1);
    switch_player(); movie_pause(host, 1);
    switch_player(); movie_frame(guest); assert(last_sound == 1);
    switch_player(); movie_pause(host, 0); movie_frame(host);
    switch_player(); movie_frame(guest); assert(last_sound == 0);
    switch_player(); movie_close(host);
    switch_player(); movie_frame(guest); assert(last_sound == 1);
    switch_player(); host = movie_open((char *)a, 0x04000000); movie_frame(host);
    switch_player(); movie_sound(guest, 0); movie_frame(guest);
    int before = sound_changes;
    slots[0].tick = now_ms() - EXPIRES_MS - 1; // P1 stopped delivering frames
    movie_frame(guest); assert(last_sound == 0 && sound_changes == before);
    movie_sound(guest, 1); assert(last_sound == 1);
    movie_close(guest);
    return 0;
}
