# Fable III co-op

This optional Win32 XLLN module targets [Fable3-Coop v2.5.1](https://github.com/LunalFresh/Fable3-Coop/tree/v2.5.1). PartyDeck stages it in each private co-op overlay. It resolves the configured peer through the mod’s friends list. Once both worlds advertise a free slot, the host chosen in Options sends one invitation through XInviteSend. The guest selects that invitation using the mod’s native Friends window. The Sanctuary remains available for manual joining after a failed attempt or disconnection.

Build from the repository root with LLVM-MinGW.

```sh
i686-w64-mingw32-clang -std=c11 -O2 -Wall -Wextra -Werror -shared -s \
  -Wl,--no-insert-timestamp plugins/Fable3/join.c plugins/Fable3/join.def \
  -luser32 -o plugins/partydeck-fable3-join.dll
```

Fable III's private co-op copy imports its XLive functions through `pdnet.dll`.
The adapter forwards the game's 101 other imports to XLiveLessNess 2.5.1.
When the game requests the same occupied private slot a second time, the
adapter verifies the local member's XUID, user index and flags before
completing the request. XLive handles new members and actual capacity limits.

```sh
i686-w64-mingw32-clang -std=c11 -O2 -Wall -Wextra -Werror -shared -s \
  -Wl,--no-insert-timestamp plugins/Fable3/session.c plugins/Fable3/session.def \
  -o plugins/pdnet.dll
```

The optional shared-speaker adapter forwards the game’s movie calls to its
installed Bink decoder. Build it from the repository root with LLVM-MinGW.

```sh
i686-w64-mingw32-clang -std=c11 -O2 -Wall -Wextra -Werror -shared -s \
  -Wl,--no-insert-timestamp plugins/Fable3/movie-audio.c plugins/Fable3/movie-audio.def \
  -o plugins/pdmovie.dll
```
