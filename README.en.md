# Windows Party for Batocera

[Français](README.md) · [English](README.en.md)

Play on one Batocera PC in split screen, connect two PCs over LAN or join an online lobby in Forza Horizon 2.

- Supports one to four players per PC and up to eight on LAN, depending on the game and mode.
- Uses existing `.wine`, `.pc` and `.wsquashfs` games from the Windows system.
- Configure games with a controller or keyboard. An on-screen keyboard is available.
- The interface follows Batocera’s language setting for French and uses English otherwise.
- Choose a display and GPU globally, then adjust the options available for each game profile.
- Multiplayer saves are separate from solo saves. Game files are shared between instances.
- Supports Xorg, Wayland, multiple displays and reconnecting a dock.

Windows Party uses PartyDeck’s Gamescope build and Batocera’s Wine runners. Bring your own games and their DLLs. Nucleus saves are not included.

## Windows Party 1.6.1

[Version 1.6.1](docs/release-1.6.1.md#english) fixes a controller freeze during rumble and lets you name FH2 lobbies. In **PartyDeck Online → Create a lobby → Lobby name**, enter up to 32 characters and press **START/Options** to confirm. Leave the field blank for an automatic name.

[Forza Horizon 2 with Horizon Connect](docs/FH2.md#english) supports split screen, LAN, hybrid and online play. FH2 requires Azimuth 1.0.4 and GE-Proton-UMU with `UMU_DIRECT_GAME`.

In **Windows Party → PartyDeck Online**, use **LB/RB** to switch games and **A/Cross** or **START** to join a lobby. Hold **Y/Triangle** to filter lobbies. **R3** opens **Create a lobby** for [FH2](docs/FH2.md#english) and [Black Ops III](docs/BLACK_OPS_III.md#boiii-online). In BO3, choose **Public** to list the party and share your BOIII friend code with guests, or keep **Unlisted** for in-game invitations. Use **LT/L2** for voice settings. Online sessions use one player per PC.

The configurator and PartyDeck Online each include [five images](assets/launchers/README.md), a description and credits. The 3D case is the thumbnail (`thumbnail`) and the flat cover is the box art (`boxart`). Updates preserve custom images and text.

Enable [PartyDeck Voice](docs/FH2.md#english) in **Settings** for LAN or online play. **HK + Up** or **Ctrl + F8** opens the in-game panel for microphone, output and individual volume controls. **HK + START** exits the session.

To upgrade from an earlier version or switch from `test/fh2` to stable, follow the [installation instructions](#installation) on each PC. Keep your profiles and saves. Use matching game builds and mods on both PCs.

## Two-PC LAN

Restart EmulationStation after updating. **Session** appears in the advanced options for the **Windows Party** system and for each game. In **PartyDeck → Settings**, **Global game mode** and **This PC’s LAN role** edit the same two system options.

Under **Session → Game mode**, select **Online** to open the server tab for the game you launch. This works as a system setting or for an individual game. If the game does not support PartyDeck Online, a message asks you to choose **Split** or **LAN** in that game’s options.

For each of the ten shared options, ES uses the game setting first, then the system setting, then the PartyDeck profile. Select **Auto** in ES to restore inheritance. To count controllers even when the system sets a fixed player count, select **Automatic discovery**.

The PartyDeck **Session** tab shows the settings used at launch. Saving a shared option creates an ES override for that game and option only. You may need to restart ES to see changes made in PartyDeck.

Set the **game profile**, **host IPv4 address** and **shared LAN code** in PartyDeck only. PartyDeck ignores old ES values for these three fields. If you previously entered an address or code only in ES, enter it in PartyDeck to use it again.

1. Under **Session → Game mode**, change **Split** (the default) to **LAN** on each PC.
2. Select **Host game** on one PC and **Join game** on the other. On a trusted network, leave **LAN pairing → Automatic** on both PCs and keep the IPv4 field blank. No code is required. If several games match, choose the host IP using a controller or keyboard.
3. Set **Players on this PC** to **Automatic** on each PC or choose a fixed number. New profiles use automatic detection. Existing choices are preserved. Turn on your controllers before launching the game. As in Split, one controller plus a keyboard and mouse may count as two players. For controllers only, disable **Allow keyboard/mouse as a player**.
4. Match game ports and network options on both sides. By default, start both profiles within 150 seconds of each other. PartyDeck tests the link before starting Wine.

**Rejoining after leaving the game.** If both PCs started together, P1 can stay in the game. Relaunch the same profile on the guest PC with the same player count. With automatic pairing, keep the same IPv4 address on that PC. PartyDeck restores the LAN for all profiles. The game must still accept players in the match or lobby.

To start with P1 before the guest first connects, choose **Session → Host startup → Start immediately** on [supported profiles](docs/LAN.md#joining-a-running-game).

**One code for all games.** Under **PartyDeck → Settings → Global LAN code**, enter the same 10 to 24 letters or digits once on each PC. LAN and hybrid sessions then use manual pairing by default. The code stays in PartyDeck. Clear the field and confirm to restore each game's pairing settings and code.

In ES, leave **LAN pairing → Auto** to inherit the global code. **Automatic discovery** explicitly requests pairing without a code for that game or system. With no global code set, you can still select **Session → LAN pairing → Manual code** to set a code for one game.

Each PC detects its inputs at launch. The waiting screen shows local controls and then the player distribution across both PCs. A single player uses the full screen, two use the chosen split and three or four use a grid. Black Ops III uses its native layout.

The host PC gets the first player numbers. With 4 + 4, the host uses P1 to P4 and the second PC uses P5 to P8. Screens and controllers are assigned locally. Each PC keeps its own saves by assigned player number. Keep the same distribution to return to the same characters. Switching back to Split restores the previous player count and host selection. **Settings → Default GPU** applies to all games.

**[LAN guide by game](docs/LAN.md#english)** · [1.6.1 release notes](docs/release-1.6.1.md#english) · [Version 1.6.0](docs/online-release.md#english)

## Version 1.5.0

- **Two-PC LAN** supports up to eight players depending on the game and mode. Under **Session**, select **Host game** on one PC and **Join game** on the other.

- **Black Ops III** installs the LAN plugins for 3 + 1 and 2 + 2 automatically. Press **R3** or **F1** for the game guide. The [BO3 guide](docs/BLACK_OPS_III.md#english) covers known limitations and the 1 + 1 campaign.
- **Borderlands 2** sets the horizontal split resolution on first launch. With auto-join enabled, DLC checks run faster and the picture may pause for a few seconds. In Split, PartyDeck recognizes the host’s lobby even when the profile’s host name is blank.
- **Diablo II Resurrected** enables Ultrawide and dedicated readability settings for two-player horizontal split. **Fable III** defaults to music on P1 only for new profiles.

### Left 4 Dead 2

- Under **Options**, all three field of view settings default to **Auto**. Each screen uses **Auto (90°)** for full screen or grid view, **Auto (75°)** for horizontal split and **Auto (105°)** for vertical split.
- For each layout, you can also choose a fixed angle from 75° to 120° in 5° steps, or choose **In-game setting** to let L4D2 control the field of view. Weapon field of view stays unchanged.
- Upgrading switches previous defaults to **Auto**. Other angles and **In-game setting** selections are preserved.
- LAN guests start with P1 by default. If joining times out, set **Options → LAN guest launch → Wait for the map** on the guest PC. Split still checks for a playable map.
- For compatible installations in `C:\game\bin`, PartyDeck supplies the path to Goldberg at launch to help prevent intermittent hangs. The original DLL, archive and saves stay intact.

## Version 1.4.2

- **Black Ops III with Wine-Proton** — The game could stop at “Steam must be installed” even with the correct runner. PartyDeck now prepares the missing component in P1’s private bottle. You can keep your current runner without installing Steam or adding another runner.
- **First launch** — If the component is missing, PartyDeck downloads a 29.4 MB package directly from Valve and shows progress. After verification, it keeps only the component needed for future launches, including offline play.

## Version 1.4.1

- **Black Ops III** — If your copy of `BlackOps3.exe` is incompatible, PartyDeck now downloads a compatible version directly from Batocera by default. The screen shows progress, data received and transfer speed. PartyDeck verifies the copy and caches it for future launches. Your original game stays intact.
- **Runner selection** — The BO3 profile also recognises versioned Wine-Proton folder names. You install your preferred runner and select it in EmulationStation.
- **Xorg on AMD** — On PCs with only AMD GPUs using the `amdgpu` driver, Gamescope’s portable Xwayland server uses PartyDeck’s bundled Mesa libraries when available. This change leaves Wayland and the system Xwayland server untouched.

## Version 1.4.0

- **Black Ops III** joins the catalogue with [BO3 Local Splitscreen 2.8.0 by LocalPlayer123](plugins/BO3/README.md) and ezz BOIII 3.1.0. Online play is limited to one player per PC. Offline, Campaign supports up to two players and Zombies and Multiplayer up to four. Turn on the controllers before launch, then press **A** on each guest controller in the lobby. Four-controller detection on Batocera still needs confirmation.
- **Black Ops III options**. Choose the game language, player names and whether to start offline. Two players can play side by side or top and bottom, with or without black bars. The in-game display settings are used by default.
- **Game guides**. Press **R3** (click the right stick) or **F1** in the configurator to open or close the selected game's guide. Check how to join and review current settings without leaving your profile.
- **Dying Light**. Two-player automatic joining waits for both players to be ready, regardless of the game language. This experimental option is off by default. Detailed logging is now optional.
- **Element TD 2**. The **GE-Proton 10-25** LAN fix covers P1 hosting and guests connecting as the map loads. The controller diagram is available under **GUIDE**.

## Version 1.3.0

- **Dying Light** joins the catalogue for 2–4 players on a private LAN. Choose the host and game language and adjust horizontal and vertical split settings independently. Once each player has completed the prologue, you can enable automatic joining for two players. This experimental option is off by default.
- **Keyboard and mouse on Wayland.** In split screen, Gamescope confines the pointer to the active window and sends relative mouse movement to the game. If you assign the keyboard and mouse to P2, that window receives input at launch and regains focus when the virtual controls close.
- **EmulationStation themes.** Windows Party uses the theme’s native artwork, including Animatics-DX. The update removes generated files that hid native artwork and restores the figurine path previously changed by PartyDeck. Custom themes are preserved. Restart EmulationStation to see the changes.

## Version 1.2.1

- **Dedicated GPU priority.** Automatic mode prefers a detected dedicated GPU even when the display is connected to the integrated GPU. Choose a card under **Settings → Default GPU**. Choose **System configuration** to keep Batocera’s GPU settings.
- **Resuming after an interrupted UMU session.** PartyDeck can clear the empty mount point that blocked a player from restarting with exit code 96, including in Fable III. Game files and saves are preserved.

## Version 1.2.0

- **Element TD 2** joins the catalogue. Each controller has its own cursor. An illustrated guide and in-game button icons show the shortcuts. Menus fit side-by-side windows and you can enlarge the HUD in a horizontal split.
- **Don’t Starve Together** now uses the full screen height in side-by-side play. You can move the camera farther back and guests automatically join Player 1’s world over LAN.

## Version 1.1.0

- **Fable III** joins the catalogue. Play together on one PC, choose who hosts and let the second player join automatically. You can mute the second player’s music to avoid hearing the soundtrack twice.
- **Multiple displays** can now be used in the same session. Assign each player a display in the player display settings. Two players sharing one display can still play side by side or one above the other.
- **Zelda – Ocarina of Time (Ship of Harkinian)** uses the full screen height in side-by-side play. The pause menu fits each half, and you can adjust the size of the buttons and minimap separately. You can also set the free-camera distance with a controller.
- **NFS Underground 2** keeps the speedometer and standings inside each player’s view. You can choose a different camera angle for horizontal and vertical splits. **NFS Most Wanted (2005)** now uses *Most Wanted Together 1.15.0* for the co-op campaign.
- **Black Ops II, Left 4 Dead 2 and Celeste** have improvements for side-by-side play, including the menus in Black Ops II, the health display in Left 4 Dead 2 and chapter selection in Celeste.
- **Backups and offline play**. Open Settings to back up or restore your PartyDeck installation, profiles and saved games. Supported mods you have already downloaded can be reused offline or exported to another PC.

[Read the 1.1.0 release notes in English and French](https://github.com/Thomson67/partydeck-batocera/releases/tag/v1.1.0)

## Installation

On **Batocera x86_64**, close all games and the configurator. Run this command in the Batocera terminal or over SSH to install the stable version.

```bash
curl -fsSL https://raw.githubusercontent.com/Thomson67/partydeck-batocera/main/install.sh | bash
```

The same command switches a test installation to the stable `main` branch and preserves your library, profiles and saves. Future updates will follow `main`.

Restart EmulationStation, then open the **Windows Party** system to find the configurator and your games. When upgrading an older installation, the installer migrates launchers and catalogue metadata and keeps the previous directory as a backup.

PartyDeck checks for native `windows-party` artwork at installation, on manual updates and when opening the configurator or a game profile. After changing themes, open the configurator and restart EmulationStation. If the theme supports the system, PartyDeck removes only its own logo override. Other themes keep the Windows layout with the Windows Party logo.

When you open the configurator or start a Windows Party game, PartyDeck checks the installed branch. If an update is available, it installs it and continues the launch. The installed version starts when you are offline. You can turn this off under **Settings → Automatic PartyDeck updates**.

Close all games before a manual update. **Settings → Update PartyDeck** updates the Batocera integration from the installed branch. **Update Runtime** downloads the official PartyDeck AppImage and checks its SHA-256 checksum and components before activation. You can also run the corresponding commands from a terminal.

```bash
/userdata/system/windows-party/windows-party mettre-a-jour-batocera
/userdata/system/windows-party/windows-party mettre-a-jour
```

Each Gamescope instance requests an open-file limit of 65,536. PartyDeck raises a lower inherited limit if the kernel permits it. The effective limits appear in `gamescope.log`. Compatible Gamescope and wlroots builds use the Xwayland cursor buffer leak fix. On Xorg, if Gamescope repeatedly recreates its display at startup, PartyDeck restarts the affected player’s instance once.

## Offline mods

PartyDeck caches catalogue packages and verifies their size and SHA-256. `dependances auditer` lists recognizable mod filenames in Windows games and their archives. `dependances verifier-maj` compares pinned releases with the projects tracked upstream. A PartyDeck branch update can then ship a tested selection.

To take resources to another PC running PartyDeck, adjust the path to your USB drive.

```bash
/userdata/system/windows-party/windows-party dependances exporter "/media/USB/partydeck-mods.zip"
/userdata/system/windows-party/windows-party dependances importer "/media/USB/partydeck-mods.zip"
```

Use `dependances lister` to see the available groups. Append group names to the export command for a smaller pack, or use `dependances preparer PROFILE` to populate the local cache only. Both installations need a compatible catalogue. Prepare the games, runners and their Steam/Mono runtimes separately. Settings and saves stay in each player's directories.

## Getting started

Open **Configure Windows Party** in EmulationStation. A new library starts empty. Press **Insert / Select → Add** and choose **From the catalogue** for a predefined profile or **Manually** for a standard profile. Select your game, set the player count and split-screen layout, then save to create its Windows Party entry.

In the library or game settings, press **R3** (click the right stick) or
**F1** to open or close the selected game's guide. You can also select
**GUIDE** at the bottom right.
The guide lists the available modes, when guests can join and what to do on
each screen. The right column explains the game-specific tabs. The footer
reflects current profile choices, including unsaved edits. Press **B** or
**Escape** to return to the same row without changing your settings.

```bash
/userdata/system/windows-party/windows-party verifier
/userdata/system/windows-party/windows-party configurer
/userdata/system/windows-party/windows-party ajouter \
  "/userdata/roms/windows/My game.wsquashfs" 2 horizontal auto
```

The library uses the full screen. Covers come from Batocera’s existing scraped media and appear above the game list at their original proportions. Navigate down from the games to **Settings**, then **Storage**. Press **Start / Options** or **F5** to launch the selected game, **Select / Share / Create** to add a game, or **HK + Start** to exit.

**Controller reconnection.** Turn on the controllers before starting the game.
If one turns off during play, turn it back on. PartyDeck keeps its slot in
solo, split-screen and LAN sessions. Controls return to neutral while it is
disconnected. Use the same USB port for receivers without a unique ID.
For Bluetooth, reconnect the same pad in the same mode.

PartyDeck presents a stable virtual controller to the game. It forwards
standard rumble when supported. Native HIDRAW features cannot pass through
this relay. If PartyDeck cannot identify a pad reliably or the relay is
unavailable, it keeps direct input. You may then need to restart the game
after a disconnection.

The [Forza Horizon 2](docs/FH2.md#dualsense-and-dualsense-edge) profile
always uses direct access for physical DualSense and DualSense Edge controllers.

Source games stay in `/userdata/roms/windows`. Windows Party entries are small launchers that reuse the original games’ scraped media. Choose the runner in EmulationStation’s Windows Party options. **Auto** inherits the original Windows game’s runner.

- For controllers using direct input, **Enable HIDRAW** offers Auto, Enabled and Disabled globally or per game. Auto inherits the original Windows setting. Each instance has access only to its assigned controllers.
- **MangoHud** offers the same three choices. Auto inherits the Windows or toolbox setting. An explicit choice applies to every player. PartyDeck uses the installed toolbox MangoHud runtime when available, otherwise Vulkan support depends on the layers installed on Batocera.
- **MangoHud profile** offers Standard (the default when explicitly enabled), Minimal (FPS) and Detailed (CPU/GPU, temperatures, RAM/VRAM and frame times). Each player gets separate Vulkan layer manifests for 32-bit and 64-bit games, including under UMU.

**Settings** below the library sets the default display and GPU. This setting applies to every game on this PC. If a display disconnects, Windows Party moves the windows to an active display and remembers the preference for reconnection. Docking or undocking repositions the windows. Internal game resolution changes on the next launch. [Display and GPU settings](docs/GLOBAL_DISPLAY_GPU.md)

**Storage** shows disk usage and lets you clean caches and logs. Saves and settings have no quota. Under **Games by size**, cleaning bottles only preserves externalized saves. Cleaning bottles and saves removes both. Either option removes saves that still reside inside the prefixes. The source game and its profile are retained.

When Wine Toolbox’s virtual controls are enabled, **HK + Select** opens the keyboard and **HK + L3** enables the mouse. **HK + Start** exits the game. Control profiles are separate for each player.

In multiplayer sessions on Wayland, Windows Party asks Gamescope to keep the
mouse in the focused window and send relative motion to the game. To dedicate
the mouse to one player, enable **Allow keyboard/mouse as a player** in
**Session**, then select **Keyboard/mouse · P1** or **Keyboard/mouse · P2**
under **Input assignment**. That player's window gets focus after placement.
In Dying Light and other games without Pad2Key, it receives the keyboard and
mouse through SDL. Closing another player's virtual controls returns focus to it.
With a controller for every player, the mouse follows window focus. Pad2Key
pointers remain independent. To compare with the previous behavior, launch
the session with `PARTYDECK_WAYLAND_MOUSE=0`. The session log shows the
requested mode on lines containing `PartyDeck Wayland mouse`.

**Sunshine and Moonlight.** Connect Moonlight before launching the game.
To play from the client PC, enable **Allow keyboard/mouse as a player**
in **Session** and select **Keyboard/mouse · P1** or **Keyboard/mouse · P2**
under **Input assignment**. In LAN mode, the choice refers to the local
player on that PC. For supported profiles, the session log shows
`Sunshine/Moonlight (SDL)` when PartyDeck detects Sunshine devices and
enables this input path. A keyboard and mouse plugged into Batocera can
then control the same player. Each local or Moonlight controller keeps
its own player assignment.

## Games in the catalogue

- Borderlands GOTY Enhanced and Borderlands 2
- Call of Duty Black Ops and Black Ops II
- Call of Duty Black Ops III · 4-player split screen
- Celeste
- Diablo II: Resurrected
- Don’t Starve Together
- Dying Light · LAN
- Element TD 2 · Pad2Key
- Fable III
- Hollow Knight
- Left 4 Dead 2
- Need for Speed Most Wanted (2005) and Underground 2
- Ship of Harkinian (Zelda OoT)
- SM64CoopDX

### Black Ops III · 4-player split screen

Link the profile to your `.wine`, `.pc` or `.wsquashfs` game. Connect one
controller per player and choose **Auto** or the controller count in
**Session**. PartyDeck launches one instance in a private view of the game.
BO3 handles the screen layout. Your usual solo launch remains available.

PartyDeck uses [BO3 Local Splitscreen 2.8.0 by LocalPlayer123](https://www.nexusmods.com/callofdutyblackops3/mods/53)
for up to four players on one PC. The original ZIP uploaded by MaxiMods11 is bundled with
permission, verified by SHA-256 and also available on the
[dependency mirror](https://github.com/Thomson67/partydeck-dependencies/releases/tag/BO3-Local-Splitscreen-v2.8.0).
See [credits and licenses](plugins/BO3/README.md).

On **LAN**, select BO3 in the configurator and press **R3** or **F1**.
A LAN profile opens the **Two-PC LAN** page directly. Press **A** or **Enter**
to switch pages. In Zombies and Multiplayer, P1 starts with the local players,
for example at **2/4 in 2 + 2**. The guest group joins automatically.
In **1 + 1 Campaign**, wait for two names on each screen before P1 selects
**Resume Story**.

The [Black Ops III LAN guide](docs/BLACK_OPS_III.md#english) covers leaving
with **B**, returning with **A**, automatic LAN plugin installation and
known issues. Tag [bo3-lan-1d02f1b](https://github.com/Thomson67/partydeck-batocera/tree/bo3-lan-1d02f1b)
preserves the tested gameplay version before the second guide page was added.

On first launch, PartyDeck downloads [ezz BOIII 3.1.0](https://github.com/Thomson67/partydeck-dependencies/releases/tag/ezz-boiii-v3.1.0)
from the mirror, falling back to the [official release](https://github.com/Ezz-lol/boiii-free/releases/tag/v3.1.0).
PartyDeck verifies and caches the download.

**Options → Download the EXE via PartyDeck** is enabled by default.
If your `BlackOps3.exe` is incompatible, PartyDeck downloads a compatible
copy directly from ezz's sources on Batocera and caches the verified file
(106 MB) for future launches. Disable the option to let BOIII offer
the download under Wine instead.

PartyDeck shows the percentage, bytes received, average speed and active
source. PartyDeck reuses a verified local or cached copy without downloading
the EXE again.

You can also place your own compatible copy at
`/userdata/system/windows-party/bo3/BlackOps3.exe`. This takes priority
even with the option off. PartyDeck verifies the size, SHA-256 and PE
checksum `06531394` before mounting the copy for this session.
The original game and `.wsquashfs` stay intact.

Choose your installed runner in the game's advanced options under
Windows Party in EmulationStation.

With **Wine-Proton**, BOIII can start without installing the Steam client on
Batocera. PartyDeck preserves custom Steam paths and checks P1’s private bottle,
Steam for Linux and the selected runner. It never searches other runners.
You can also supply your own copy of `SteamService.exe` in
`/userdata/system/windows-party/bo3/legacycompat/`.

If the component is missing, keep Batocera online for the first launch.
PartyDeck shows progress while downloading a 29.4 MB package from Valve.
It checks the package and extracted file against the SHA-256 hashes in the
[dependency manifest](https://github.com/Thomson67/partydeck-dependencies/blob/9aa0cdaf9a64a740600fe1d4d1576ac2bf42855f/externes/BO3-Steam-legacycompat-1792618285.json).
PartyDeck caches only `legacycompat/SteamService.exe` and registers it as
`steam.exe` in P1’s private bottle. Later launches can reuse the file offline.
This step is independent of the `BlackOps3.exe` download option and does not
enable Steam Input.

For games with T7 Patch, the ezz session prefers Wine’s built-in sound library.
When the DLL pair matches, it temporarily uses the Valve API from
`steam_api64_o.dll`. The solo game and `.wsquashfs` file stay unchanged.

If BO3 crashes before reaching the menu, retry once after the compatible
executable downloads. If it still crashes, note the startup error message
and check the latest PartyDeck session log.

Turn on all controllers before launching PartyDeck. **Online play is limited
to one player per PC.** Split screen is only available offline.

For local solo or split screen, select **Play Offline** in the game or enable
**Options → Start offline** in PartyDeck. Choose **Campaign** (up to 2 players),
**Zombies** or **Multiplayer** (up to 4). In the lobby, each guest presses
**A** to join or **B** to leave. To play online again, disable **Start offline**
and relaunch. The ezz client retains network access.

In **Options**, two settings apply to two-player split screen.

- **Two-player orientation** offers **Horizontal** (top and bottom) or
  **Vertical** (left and right).
- **Two-player view** offers **Fullscreen** (Fill Screen in ezz) to fill each half of the screen
  or **Black Bars** to keep the original framing on widescreen displays.

Both default to **In-game setting**, leaving each choice to BO3. The mod
handles three- and four-player layouts.

**Game language** keeps the in-game setting by default. Choose an installed
language pack to override it. PartyDeck checks the core files in `zone` and
uses a temporary copy of `localization.txt` for this session, leaving the
original file intact.

If P2 is missing, connect both controllers before launch and select
**Session → Players → 2**. If **Options → Controls → Split Screen** lists only one
controller, check that EmulationStation recognizes both controllers.
For direct input, you can also change **Enable HIDRAW** for this game
in Windows Party and relaunch.

The author specifies Steam Input for their Steam setup.
Four-controller detection under Wine on Batocera still needs testing.

### NFS Underground 2 · LAN races

For automatic joining, use the **North American PC version 1.2** with an ASI
loader and a `scripts` folder. Press **R3** or **F1** to open the guide. In
**Session**, choose **Split** on one PC or **LAN** on two PCs.

All **seven Network options** are on by default. Check them on each PC if
you already have a saved profile. For automatic discovery, both PCs must
agree on **Host on P1 and join automatically** and **Show all race types**.

1. **Only P1** selects **LAN** in the game. Guests wait at the main menu. PartyDeck hosts the server and connects guests. If prompted for a name, press **LB + RB** or **L1 + R1** to enter and confirm it.
2. **Everyone chooses a car.** P1 creates a race. With five or six players, choose **URL**. Other races support up to four.
3. **Guests open the race lobby list.** It refreshes about every three seconds. Guests automatically join the only visible lobby with their chosen car. If several lobbies appear, select P1’s. Confirm if prompted.

To select a server manually, turn off both automatic hosting and automatic
server joining on each PC. To choose only the lobby yourself, turn off
**Join the race lobby with the selected car**.

With two players on a 1920 × 1080 screen, PartyDeck requests 1920 × 540 per
player for a horizontal split and 960 × 1080 for a vertical split. Set each
split’s field of view separately in **Options**. The unlock and music settings
require **Extra Options**.

For **2 to 4 players on one PC**, leave `SingleCoreAffinity = 1` enabled
if your version of Widescreen Fix offers it. If several games are pinned to
the same logical CPU, PartyDeck redistributes their pinned threads, giving
each game a separate physical core when possible. When there are fewer cores
than players, PartyDeck balances the load across the available cores.
Other threads, refresh rate, frame limit and VSync keep their existing settings.

Each LAN PC handles its own players. In a **1 + 3** session, J1 keeps the
original settings and the other PC automatically distributes J2, J3 and J4.

### NFS Most Wanted (2005) · LAN races and Together campaign

Use the **1.3** PC game. Press **R3** or **F1** in the configurator to open
the guide. Choose **Split** or **LAN** in **Session** to play on one or two PCs.
Both setups support races and the campaign.

**P1 chooses for the whole group.** In **Options → Multiplayer mode**, keep
**Choose at launch** to see both modes with 2–4 players, or set a fixed mode
on P1’s PC. The guest PC follows P1’s choice. Solo play skips the prompt.
With 5–8 players, only Together is available and the default setting starts
the campaign directly.

**To switch modes**, quit the game on each PC and relaunch it from PartyDeck.
If a car appears twice or bounces in place, check that P1 selected **LAN races**
in PartyDeck. This mode starts without the Together mod. Returning to the
game menu and disconnecting guests leaves the mod loaded.

#### LAN races · 2–4 players

1. P1 selects **LAN races** in PartyDeck. On two PCs, use the same setting for **LAN races → P1 hosts and all guests join automatically**. This option is on by default. Existing profiles keep their saved setting.
2. Open **LAN** in the game on every screen. With automation on, PartyDeck enters player names, P1 creates the server and guests join if P1 is the only host. In manual mode, P1 creates the server and each guest selects it.
3. P1 creates the race. Once on the server, each guest selects the race lobby and a car. If the countdown starts, let it finish.

If the name prompt stays open, use **LB + RB** or **L1 + R1** with the
name entry shortcut enabled under **Options**.

#### Together campaign · 2–8 players

1. P1 selects **Together campaign**. PartyDeck sets up [StCost’s Most Wanted Together 1.16.0](https://github.com/StCost/nfs-most-wanted-together/releases/tag/v1.16.0). P1 hosts and guests join automatically even if LAN race automation is off.
2. On each screen, create or select a profile and start the career. You can leave the Together menu closed. Keep the **Host/Join** roles and IP address set by PartyDeck.
3. Start the prologue together or meet in free roam once everyone has finished the prologue. If one player is in free roam and another is still in the prologue, they may be connected but unable to see each other’s cars.

With Extra Options installed, the **Together** tab lets you skip the prologue
on each PC. You can also adjust world loading around your partner there.

##### Check the Together connection

In the campaign, press **F8** in the active window. Check for **Connected**
on every screen, with **HOST** on P1 and **CLIENT** on each guest.

If joining stalls, wait 30 seconds in the game. Check that all players chose
the Together campaign, are running PC version 1.3 and have the same mod version.
If every screen shows **Connected** but the cars are missing, check each
player’s prologue progress. PartyDeck disables Together in **LAN races**
to prevent duplicate cars.

#### Graphics and split screen

Under **Graphics**, choose **Keep current settings** (default), **Low**,
**Medium**, **High** or **Max**. Presets adjust the overall detail level,
world and car detail, shadows, reflections and texture filtering.
**Anti-aliasing** and **VSync** keep their current settings by default.
**Visual treatment** defaults to off. All three are independent of the
preset and apply to all players on this PC.

For **Anti-aliasing**, choose **Keep current**, **Disabled**, **SMAA (mod)**
or **MSAA (game)**. MSAA levels 1–3 correspond to positions on the in-game
FSAA slider. Available levels depend on your GPU and driver. SMAA uses
Widescreen Fix or Fusion Fix and disables the game's MSAA, so the in-game
slider will read zero with SMAA enabled. Selecting MSAA disables SMAA.

In two-player split screen, PartyDeck requests each window’s resolution at
startup, for example 1920 × 540 horizontally or 960 × 1080 vertically on a
1920 × 1080 display.
With the September 12, 2026 Widescreen Fix in registry mode, PartyDeck checks
the video settings in each player's Wine prefix when the game starts.
Portable mode uses `Settings.ini`.

### Don’t Starve Together

When two players share a screen side by side, leave **Fullscreen** on to fill
each half. In the profile options, **Camera distance in vertical split-screen**
sets the initial distance from 100% to 160% in 10% steps. The default is 130%.
Manual zoom still works and this setting leaves horizontal split-screen unchanged.

If the bottom player uses the mouse, choose **Session → Input assignment →
Keyboard/mouse · P2** on that PC and leave **Fullscreen** on. PartyDeck aligns
the game window with its half of the screen from the title menu onward.
In LAN play, P2 here means the second player on that PC.

Player 1 creates or resumes an offline world. PartyDeck makes room for the
players in the session up to the game mode’s limit. Guests wait at the menu
and join automatically once Player 1 is ready.

### Dying Light · LAN

Experimental profile for the original Dying Light (`DyingLightGame.exe`).
Select **Dying Light · LAN** in the catalogue and link your game. Private LAN
is enabled by default for two to four players.

1. In local Split, select the campaign to join under **Options → Host player**. On two PCs, P1 on the host PC hosts the game. Players keep their controls, identities and saves.
2. Finish the prologue with each player. Under **Play**, select **LAN** in each window (Y on an Xbox controller).
3. Load each player’s campaign and dismiss tutorials and dialogs. By default, guests pause and join the selected host through **Matchmaking**.

**Options → Automatically join the host** enables one experimental Quick Join
attempt per guest for two to four players. This is off by default. Enable it
on both PCs and leave guest controls idle. In a 2 + 2 session, P2 on the host
PC and P3 and P4 on the guest PC each try to join P1. When the guest PC
returns, only its own players attempt to rejoin.

In every game language, PartyDeck checks each guest and the host separately.
Both HUDs must remain visible with no dialogs and UDP ports 20101 and 20111
open on both sides. If PartyDeck detected both campaigns starting, the base
delay is **2 seconds** of stable gameplay. Otherwise, it is **4 seconds on
the guest PC** and **12 seconds on the host PC** or in local Split. Attempts
on the same PC are staggered by two seconds on the guest PC and three seconds
elsewhere. In a 2 + 2 session, P3 and P4 typically open the pause menu after
**4 and 6 seconds** of stable gameplay. Game loading time is additional.
A dialog, a missing HUD or a closed port resets the affected timer.
PartyDeck does not read on-screen text.

All players load the same UI markers in their private files. Small blue and
purple marks identify the HUD, dialogs and buttons. Only the guest receives
keystrokes. PartyDeck uses the arrow keys if needed and waits for **Matchmaking**
and then **Quick Join** to be highlighted before pressing Enter. For the next
six seconds it can confirm once if both a Yes/No dialog and its Yes button
are visible. It does not read the question. Confirm other prompts yourself.
A closed prompt alone does not confirm a connection.
If **Matchmaking** stays grey in a pause menu PartyDeck
just opened, PartyDeck resumes play only if **Resume** is still selected.
It can reopen pause up to twice, each time after 20 seconds of steady
gameplay with the ports open. If you enter
**Matchmaking** yourself, PartyDeck leaves control to you.
Turn off automatic joining and relaunch the game to remove the marks.

**Options → Game language** applies at the next launch. Select an installed
language or leave **In-game setting** selected. PartyDeck downloads no language packs.

On the private LAN, PartyDeck handles the guest connection issue reported
for version 1.55 by [Gyom03](https://github.com/Gyom03/DL-LAN-join-fix).
When a guest tries to join the host on UDP port 0 (or 9 after Wine translation),
PartyDeck uses port 20101. With three or four players and auto-join enabled,
PartyDeck directs guest UDP broadcasts on port 20111 to the host to keep
guests from discovering each other’s campaigns.
If manual search finds no games, check that all campaigns show **LAN**.
Confirm the connection in the game.

Your build must offer LAN mode. Lobby discovery may depend on the game
version. If an existing `NemirtingasEpicEmu.json` is found beside the game
or in `nepice_settings`, PartyDeck mounts a private copy for each LAN player.
Player 1 keeps their valid IDs. Players 2–4 receive distinct, stable IDs and may
see different progress. The original file stays intact. PartyDeck does not
install an emulator.

#### Display

PartyDeck always fits Gamescope and each player’s private `video.scr` to the
window size. On a 1920 × 1080 display, two players get 960 × 1080 each side
by side or 1920 × 540 each in a top and bottom split.

Each player keeps their graphics settings in their own `video.scr`, even when
switching split layouts. PartyDeck reapplies active split settings at launch.
When an override ends, PartyDeck restores the previous in-game value for that
setting.

With two players side by side on **wine-proton**, PartyDeck requests a
borderless window matching each Gamescope display. At startup PartyDeck
checks the game windows and resizes them if needed. Other runners keep
their existing display mode.

For two players sharing a screen, **Display** offers independent **Horizontal
split** and **Vertical split** presets. You can configure both without
changing the session. PartyDeck uses the selected split at launch.

- **Automatic** sets HUD size to 140% and missions, text and buttons to 160%. It keeps the in-game field of view for horizontal split and adds 45° for vertical split.
- **Game defaults** restores the original interface and field of view for that split.
- **Custom** shows field of view and HUD size. When the HUD is enabled, you can also adjust mission text and other text and buttons separately. Each split keeps its own values when you change modes.

Existing profiles start with the previous shared interface settings for both
splits. If you previously set a horizontal field of view offset, horizontal
split switches to **Custom** to keep your choice.

Offsets replace `ExtraGameFov` in 5° steps, from **−25° to +50°** horizontally
and **+0° to +60°** vertically. **+0°** restores the base view. The engine may
limit extreme values.

#### HUD and menus in vertical and horizontal split

Under **Display → Custom**, **HUD size** moves health,
progress and the minimap towards the top and equipment indicators towards the
bottom. Choose **100%** for repositioning alone or increase the size up to
**160%**. The default is **140%**. **Mission text** scales
objectives below the minimap independently from **100%** to **200%**, with
**160%** as the default.

In horizontal split, health and the player list sit near the left edge.
The minimap and objectives sit near the right edge. XP bars stay centred.

**Text and buttons** adjusts interaction prompts, controller
icons, multiplayer messages and dialogue from **100%** to **200%** (default
**160%**). At **100%**, prompts keep their original size. To fit each player’s
window, tutorial and content unlock cards are capped at **160%** in vertical
split and about **127%** in horizontal split. The horizontal layout also
uses slightly smaller text below the images to fit the card.
Dialogue is capped at **165%** and hints at **170%**. Mission text keeps its own setting.

At **140%** HUD size, teammate names and bars scale to **200%** in the roster
and over the character. Selection wheels scale to **180%** in vertical split
and about **161%** in horizontal split. At **100%** HUD
size, these elements retain their original sizes.

**Text and buttons** also adjusts the map, quests, inventory,
blueprints, skills, storage and outfits. At **160%**, menus grow from the centre
by **4%** in vertical split and **24%** in horizontal split.
Map cursor labels grow **40%** within their panels. In **Quests**, the
summary, journal and objectives use larger type. The summary also uses a
brighter text colour. In horizontal split, the black background covers
the lists in Inventory, Blueprints, Storage and Outfits. The number of
visible rows adjusts to the zoom level to keep the bottom controls clear.
**Outfits** also reserves space for the character selector.
Menus stop growing at this setting. Choose **100%** to keep the original menus
while retaining the adjusted HUD placement.

Restart the session after changing a setting. Choose **In-game setting**
for HUD size to restore both the original positions and text. The main menu,
crosshair and world markers keep their positions. Solo play, individual screens
and grids keep their original interface.

PartyDeck adapts `hud.xui` and, when available, `hud_overlay.xui`, gameplay
menus and tutorial fonts in a private copy of `DW/Data3.pak` for the
session. Unrecognized optional panels keep their original appearance.

#### DualSense controller

Connect DualSense or DualSense Edge controllers over USB or Bluetooth before starting
multiplayer. PartyDeck automatically enables the bundled XInput bridge for each detected
DualSense, including on existing profiles. Each player gets a virtual Xbox 360 controller.
The bridge sends its input to the first XInput slot in that player's game window.
You can leave the HIDRAW setting unchanged.

The game displays Xbox prompts. Vibration and adaptive triggers are disabled.
If the game already includes a matching XInput DLL, PartyDeck preserves it and uses
the virtual controller alone. If `uinput` is unavailable, the runner handles conversion.

### Element TD 2 · Pad2Key

Choose this profile in the catalogue. Gamescope pairs each controller with
a virtual mouse and keyboard dedicated to its window. Both sticks move the
same cursor. To play with one controller and a physical keyboard, enable
**Allow keyboard/mouse as a player** in **Session** and select
**Keyboard/mouse · P2** under **Input assignment**.

In **GUIDE**, select **View controls** with **A** or **Enter**.
Use **Left / Right** or **LB / RB** to switch between the standard controls
and the LB shortcuts. Press **B** or **Escape** to return to the game guide.

The buttons follow the Xbox layout. Hold **LB** before pressing a button.
Keep **LB** held to use several shortcuts in a row.

| Button | Press alone | With LB |
|---|---|---|
| A (bottom) | Left click | D (Darkness) |
| B (right) | Right click | W (Water) |
| X | A (Arrow) | F (Fire) |
| Y | C (Cannon) | N (Nature) |
| RB | L (Light) | E (Earth) |
| R3 (right stick click) | U (Upgrade) | P (Periodic) |

Click the left stick (**L3**) to sell the selected tower (**X**).
The D-pad sends arrow keys and **Start** sends Escape. Hold a mouse
button while moving the cursor to drag.

In a match, tap **Select** (the Xbox **View** button with two rectangles)
to open the **Tower Table**. Pad2Key sends **Space** on release so you can
still use **Select + Start** to exit if Select is your Batocera hotkey.

**Options → Controller icons in the HUD** is on by default. On the build bar,
the shortcuts **A C L D W F N E P** appear as **X**, **Y**, **RB**, **LB + A**,
**LB + B**, **LB + X**, **LB + Y**, **LB + RB** and **LB + R3**. The **Select** symbol
replaces **Space** on the last button. When you select a tower, its panel
shows the same six element prompts, **R3** to upgrade (**U** on the keyboard)
and **L3** to sell (**X** on the keyboard). You can still click the buttons. A player assigned
a physical keyboard or mouse keeps the letters in their window. Sharing a
keyboard for chat leaves the controller prompts in place.

The icons follow the standard tower order in version 1.9.5. If you have changed
the in-game shortcuts, turn this option off and restart the game to restore
the letters. The original game files stay intact.

At each launch, PartyDeck uses the US QWERTY layout in controller windows.
With the default bindings and chat closed, **X** selects **Arrow** and
**LB + B** selects **Water**. A keyboard shared for chat also uses QWERTY
in these windows. Batocera and a player assigned a keyboard and mouse
keep their usual keyboard layouts.

**R2/RT** zooms in and **L2/LT** zooms out in that player’s window. Tap a
trigger for one mouse wheel step or hold it to keep zooming. Holding both
triggers pauses the zoom.

In **Options**, adjust cursor speed separately for each stick. The left stick
keeps your existing setting from 50% to 200%. The right stick defaults to 100%.
You can disable it or choose 25% to 200% in steps of 25. Try 50% on the right
for precise tower placement. If you move both sticks at once, the one tilted
further controls the cursor.

The mapping is built in and leaves your solo `.keys` file untouched.
Wine Toolbox virtual controls are disabled for this profile.

When two players share a screen top and bottom, go to
**Options → HUD size (horizontal split)**. Both players use the original
size at 100% and can switch to 110%, 125%, 150% or 175%. At 1920 × 540 per
player, try **150%**, save and relaunch the game. This enlarges the
scoreboard, resources, wave controls, tower controls and minimap. The
damage tracker moves next to the resources. PartyDeck limits the increase
on narrower screens. Menus and camera zoom stay unchanged.

In multiplayer, **Options → Music on player 1 only** is on by default.
Player 1 keeps their usual music volume and everyone keeps their sound
effects. To restore the previous music volumes, turn the option off,
save and relaunch the game. A volume already set to zero stays at zero.

For two players side by side, each window keeps its native resolution.
On version 1.9.5, PartyDeck automatically scales down oversized submenus,
including the lobby list, the lobby itself and the settings panel opened
from either the main menu or the in-game pause menu. In narrow windows,
the scoreboard sits at the top left. The wave selector and the Start Game
button sit side by side just below it. Resources and the damage tracker stay
on the right. At 960 × 1080 per player, these panels are 20% smaller.
At the bottom, the build bar and the selected tower’s panel fit in the
space to the left of the minimap. To keep the Arrow and Cannon descriptions
in view, PartyDeck shifts the tooltip’s background, text and icons together
to the right. At 960 × 1080 the tooltip keeps its original size. The minimap
and main menu stay unchanged.
These changes only last for the session.

**Private LAN** is on by default for multiplayer. PartyDeck sets the
[self-hosted LAN region](https://steamcommunity.com/app/1018830/allnews/) in
each player’s active Wine prefix at launch. If the game already includes
`steam_settings/configs.user.ini` and `configs.main.ini` under
`Element TD 2_Data/Plugins/x86_64`, each instance gets a separate local identity
(**PartyDeck J1**, **PartyDeck J2**, etc.) and the addresses of the other
players. The original game archive stays intact.

A **Self-hosted (LAN)** lobby may be missing from the game list. Wait until
all players are at the main menu. One player selects **Multiplayer → Create
Game**, then clicks **Invite** below the player list. Everyone else stays at
the main menu. PartyDeck configures automatic invitation sending and acceptance
between players in this session.

For games already using Goldberg, PartyDeck prepares an
[invite-capable build](https://github.com/Detanup01/gbe_fork/releases/tag/release-2026_09_27)
and checks its SHA-256 digest. The first launch may need Internet access for
this download. Only the private LAN windows use this temporary override. If
the build is unavailable, the original plugin stays in place and the **Invite**
button may have no effect. Disabling private LAN leaves region selection
and invitations to the game on the next launch.

### Other games

For other games, choose the **Standard** profile. Support for running several instances depends on the game.

[Game profile and automatic connection guides](docs/)

## Directories and migration

| Location | Contents |
| --- | --- |
| `/userdata/system/windows-party/` | Application and dependencies |
| `profiles/` | Game profiles |
| `templates/` | Shared SoH and SM64CoopDX configurations |
| `desktop.json`, `storage.json` | Global settings |
| `runtime/<game>/j1…j4/` | Private working data for each player |
| `logs/` | Logs |
| `releases/`, `assets/` | Binaries and artwork |
| `archive/legacy/` | Older test files archived during migration |
| `/userdata/system/windows-party-library/` | EmulationStation launchers and metadata |
| `/userdata/saves/windows-party/` | Externalized player saves and links from older installations |
| `/userdata/system/wine-bottles/windows-party/` | Private bottles, Windows base files and shared objects |

Updates migrate the old catalogue from `/userdata/roms/windows-party/` and retain the previous directory for rollback. Identical Windows files use shared read-only layers with private writes for each player. Storage reports bottles and saves separately. [Shared Windows files (French)](docs/SHARED_BOTTLES.fr.md)

Migration preserves profiles, settings, saves and user files. It rewrites recognized launchers to use the `windows-party` command and archives identifiable test files and launchers. Compatibility links, including the old installation path and `party → runtime`, keep absolute paths inside existing Wine prefixes working. New launchers use the canonical path. Custom scripts are preserved.

## Logs and UMU

Each launch writes its main log to `/userdata/system/windows-party/logs/partydeck-<date>-<id>`. PartyDeck checks each Gamescope compositor before starting Wine and retries the affected compositor once if the Vulkan display is recreated in a loop. Each player’s Gamescope log is at `runtime/<game>/jN/logs/gamescope.log`. During split-screen play, PartyDeck returns recreated or recentered windows to their assigned areas.

UMU logs are stored in `runtime/<game>/jN/umu-logs/runner-*.log`. When enabled, Proton logs are in the adjacent `proton-logs/` directory. Install the required UMU/Steam runtime before using private LAN. The private network has no default route, which lets UMU 1.4.4 detect offline mode. The LAN verifier checks this before exchanging UDP packets between players.

## Development

The Git repository includes the regression tests. Distribution archives exclude tests and development notes.

## Uninstalling Windows Party

Open **Settings → Uninstall Windows Party** in the configurator. The confirmation defaults to **Cancel**. Confirming removes the application, caches, profiles, generated launchers and EmulationStation system. Restart EmulationStation afterwards.

Saves remain in `/userdata/saves/windows-party`. Before cleanup, the uninstaller moves private prefixes, identities and legacy data that may contain progress into `.uninstall-preserved` under that directory. Reinstalling restores persistent player data. Other recovery archives stay available. Unrecognized custom files are kept and reported.

Original Windows games, shared runners and other Batocera tools are preserved. An active session or a remaining mount blocks uninstallation. Updating Windows Party never triggers an uninstall.

### Full PartyDeck backup

In **Configure Windows Party → Windows Party Settings → PartyDeck backups**, create an archive or select one to restore from `/userdata/backups/partydeck/`. Close game sessions first. The command line also accepts paths on mounted USB drives or network shares.

```bash
/userdata/system/windows-party/windows-party sauvegarde exporter "/userdata/backups/partydeck/my-session.zip"
/userdata/system/windows-party/windows-party sauvegarde importer "/userdata/backups/partydeck/my-session.zip"
```

The archive includes the PartyDeck installation (profiles, settings, runtime, mods, downloaded dependencies and caches), its EmulationStation library, private player prefixes and saves. On another machine, install PartyDeck first and provide external games and runners at the paths used by the profiles. Only restore trusted personal archives, since they contain the launcher and executables. Allow space for the extracted archive alongside the current installation. Replaced directories are kept beside their original locations with a `.before-import-…` suffix.
