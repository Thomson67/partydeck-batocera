# Underground 2 LAN menus

The plugin is loaded in a player's private view by the game's ASI loader.
It checks the North American 1.2 executable before patching an unused call
from its main loop. Existing hooks at that site take precedence. The plugin
uses the game's own LAN actions on the server list and the race lobby browser.

Build from the repository root with Zig 0.15.2.

```sh
object=$(mktemp --suffix=.o)
zig cc -target x86-windows-gnu -std=c11 -Wall -Wextra -Werror -O2 \
  -c plugins/NFSU2/lobby.c -o "$object" &&
SOURCE_DATE_EPOCH=0 zig cc -target x86-windows-gnu -shared -s -nostdlib -lkernel32 \
  -Wl,-e,DllMain@12 -Wl,--out-implib,"$object.lib" "$object" \
  -o plugins/partydeck-nfsu2-lobby.asi
rm -f -- "$object" "$object.lib"
```

The optional driving-camera module uses the angle store documented in
ThirteenAG/WidescreenFixesPack's NFSUnderground2.FusionFix/Rendering.ixx.
PartyDeck supplies the selected split's camera angle via a private INI.
The module requires the North American 1.2 entry point and a unique
unmodified camera instruction. Build it with the same commands as the
lobby module above, using fov.c and partydeck-nfsu2-fov.asi.
