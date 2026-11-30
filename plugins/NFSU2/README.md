# Underground 2 LAN menus

The plugin is loaded in a player's private view by the game's ASI loader.
It checks the North American 1.2 executable before patching an unused call
from its main loop. Existing hooks at that site take precedence. In the LAN
browser it uses the game's Refresh and Join routines. The host setup mode
sends the same accept messages as the controller on the relevant LAN menus.

Build from the repository root with Zig 0.15.2.

```sh
object=$(mktemp)
zig cc -target x86-windows-gnu -std=c11 -Wall -Wextra -Werror -O2 \
  -c plugins/NFSU2/lobby.c -o "$object" &&
SOURCE_DATE_EPOCH=0 zig cc -target x86-windows-gnu -shared -s -nostdlib -lkernel32 \
  -Wl,-e,DllMain@12 -Wl,--out-implib,"$object.lib" "$object" \
  -o plugins/partydeck-nfsu2-lobby.asi
rm -f -- "$object" "$object.lib"
```
