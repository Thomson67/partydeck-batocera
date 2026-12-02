# Most Wanted 2005 split-screen startup

PartyDeck loads this ASI in each player's private game view. It checks the PC v1.3 executable and sends the Windows `1` key to J1's game after five seconds on the LAN server list and when the game window has focus. PartyDeck also tries sending the key on J1's Xwayland display if J1 remains on the list.

The LAN client records the private peer selected in the server browser. If the redirector returns `127.0.0.1`, the client keeps that peer, as long as it is another player in PartyDeck's isolated LAN. Hosting on the local instance continues through the game's own loopback connection. The hook checks the original call targets before changing them.

PartyDeck stores the player resolution as the game's normal video preference. For the official Widescreen Fix ASI dated September 12, 2026, PartyDeck checks the complete SHA-256 before enabling a hook for the game's video defaults. Some builds reset the loaded resolution during graphics detection. The hook restores the player mode from the initialized Widescreen Fix mode table when this happens during startup. The ASI loader initializes Widescreen Fix normally, and the game applies the video settings through its own rendering path. `speed.exe` and Widescreen Fix stay intact on disk.

Build from the repository root with Zig 0.15.2.

```sh
object=$(mktemp --suffix=.o)
zig cc -target x86-windows-gnu -std=c11 -O2 -Wall -Wextra -Werror \
  -c plugins/NFSMW/launch.c -o "$object" &&
SOURCE_DATE_EPOCH=0 zig cc -target x86-windows-gnu -shared -s -nostdlib -luser32 -lkernel32 \
  -Wl,-e,DllMain@12 -Wl,--out-implib,"$object.lib" "$object" \
  -o plugins/partydeck-nfsmw-launch.asi
rm -f -- "$object" "$object.lib"
```
