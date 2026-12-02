# Most Wanted 2005 split-screen startup

PartyDeck loads this ASI in each player's private game view. It checks the PC v1.3 executable and only sends the native Xbox Y menu event on J1's LAN server list after five seconds on that screen. The front-end queue and the button event are documented in the MWTogether v1.10.7 sources (`src/boot.inl` and `src/nativeui.cpp`).

For the official Widescreen Fix ASI dated September 12, 2026, PartyDeck checks the complete SHA-256 before enabling the startup resolution hook. `WSF_MODE_LIST`, `WSF_MODE_INDEX`, and `WSF_GET_MODE` refer to the mode table, game index pointer, and `GetRacingResolution` in that build. The hook chooses from the mod's existing modes while the game starts, then returns control to the video menu. `speed.exe` and Widescreen Fix stay intact on disk.

Build from the repository root with Zig 0.15.2.

```sh
object=$(mktemp --suffix=.o)
zig cc -target x86-windows-gnu -std=c11 -O2 -Wall -Wextra -Werror \
  -c plugins/NFSMW/launch.c -o "$object" &&
SOURCE_DATE_EPOCH=0 zig cc -target x86-windows-gnu -shared -s -nostdlib -lkernel32 \
  -Wl,-e,DllMain@12 -Wl,--out-implib,"$object.lib" "$object" \
  -o plugins/partydeck-nfsmw-launch.asi
rm -f -- "$object" "$object.lib"
```
