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

Build the adapter from the repository root with Zig 0.13 and GNU ld
with i386pe support. Keep the ordinal forwards in `session.def` intact.

```sh
(
  set -eu
  tmp=$(mktemp -d)
  trap 'rm -rf -- "$tmp"' EXIT
  zig cc -target x86-windows-gnu -std=c11 -O2 -Wall -Wextra -Werror \
    -fno-stack-protector -c plugins/Fable3/session.c -o "$tmp/session.o"
  printf '%s\n' 'LIBRARY KERNEL32.dll' EXPORTS 'GetModuleHandleW@4' \
    'GetProcAddress@8' 'SetEvent@4' > "$tmp/fablekernel.def"
  zig dlltool -m i386 -k -d "$tmp/fablekernel.def" -l "$tmp/fablekernel.lib"
  ld -mi386pe --shared -e 0 -s --no-insert-timestamp -o "$tmp/pdnet.dll" \
    "$tmp/session.o" plugins/Fable3/session.def "$tmp/fablekernel.lib"
  cp "$tmp/pdnet.dll" plugins/pdnet.dll
)
```

The optional shared-speaker adapter forwards the game’s movie calls to its
installed Bink decoder. Build it from the repository root with LLVM-MinGW.

```sh
i686-w64-mingw32-clang -std=c11 -O2 -Wall -Wextra -Werror -shared -s \
  -Wl,--no-insert-timestamp plugins/Fable3/movie-audio.c plugins/Fable3/movie-audio.def \
  -o plugins/pdmovie.dll
```
