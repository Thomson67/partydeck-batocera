# PartyDeck LAN for D2RLoader

The plugin uses the UI services of D2RLoader 1.3.1-beta, 1.4.0-beta and 1.4.1-beta with plugin ABI 4. It acts when a player
opens Multiplayer with their offline character. PartyDeck sets LAN Only and
the Direct Join address in the player's private D2RLoader state. Guests wait
for PartyDeck to observe the host's TCP listener.

PartyDeck chooses one loader per session. Horizontal Ultrawide on either PC
requires 1.4.0-beta on both PCs. Early hosts also use this version to support
guests who join later. Other sessions use 1.4.1-beta. Returning guests follow
the running host. Only players on the requesting split screen use Ultrawide.

PartyDeck checks the archive and installs its executable, core and MPQ in each
player's private game view. The original game archive can keep its older loader.
The launcher logs the selected runtime version.

Fine zoom sets the game's camera level after `LocalPlayerReady`, including
with manual LAN joining. Hold L3 and R3 for half a second to toggle between
the configured zoom and the original camera level captured on entering
the game. Release the sticks before toggling again. Camera changes depend on
matching both native camera routines and their shared timing constant.
The original camera controls remain available during play.

Build from the repository root with Zig 0.15.2 and the
[D2RLoader Plugin SDK](https://github.com/D2RLoader/PluginSDK) at
`bb0b48e080c51c37fc8296ee415d9daaba7ee33d`. Set `D2RL_SDK` to the SDK checkout.

```sh
resource=$(mktemp --suffix=.res)
zig rc /I "$D2RL_SDK/include" /fo "$resource" plugins/D2RLoader/partydeck_lan.rc &&
  zig c++ -target x86_64-windows-gnu -std=c++20 -O2 -shared -s \
    -isystem "$D2RL_SDK/include" plugins/D2RLoader/partydeck_lan.cpp "$resource" \
    -o plugins/d2rl-partydeck-lan.dll
rm -f -- "$resource"
```
