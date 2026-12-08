# Fable III co-op

This optional Win32 XLLN module targets [Fable3-Coop v2.5.1](https://github.com/LunalFresh/Fable3-Coop/tree/v2.5.1). PartyDeck stages it in each private co-op overlay. It resolves the configured peer through the mod’s friends list. Once both worlds advertise a free slot, the host chosen in Options sends one invitation through XInviteSend. The guest selects that invitation using the mod’s native Friends window. The Sanctuary remains available for manual joining after a failed attempt or disconnection.

Build from the repository root with LLVM-MinGW.

```sh
i686-w64-mingw32-clang -std=c11 -O2 -Wall -Wextra -Werror -shared -s \
  -Wl,--no-insert-timestamp plugins/Fable3/join.c plugins/Fable3/join.def \
  -luser32 -o plugins/partydeck-fable3-join.dll
```

The optional shared-speaker adapter forwards the game’s movie calls to its
installed Bink decoder. Build it from the repository root with LLVM-MinGW.

```sh
i686-w64-mingw32-clang -std=c11 -O2 -Wall -Wextra -Werror -shared -s \
  -Wl,--no-insert-timestamp plugins/Fable3/movie-audio.c plugins/Fable3/movie-audio.def \
  -o plugins/pdmovie.dll
```
