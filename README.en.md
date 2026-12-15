# Windows Party for Batocera

[Français](README.md) · [English](README.en.md)

Play a Windows game in split screen on a single Batocera PC. Each player gets a separate game instance, window and controller.

- Supports one to four players, with horizontal or vertical split screen for two.
- Uses existing `.wine`, `.pc` and `.wsquashfs` games from the Windows system.
- Configure games with a controller or keyboard. An on-screen keyboard is available.
- The interface follows Batocera’s language setting for French and uses English otherwise.
- Choose a display and GPU globally, then adjust the options available for each game profile.
- Multiplayer saves are separate from solo saves. Game files are shared between instances.
- Supports Xorg, Wayland, multiple displays and reconnecting a dock.

Windows Party uses PartyDeck’s Gamescope build and Batocera’s Wine runners. Bring your own games and their DLLs. Nucleus saves are not included.

## What’s new since version 1.1.0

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

```bash
/userdata/system/windows-party/windows-party verifier
/userdata/system/windows-party/windows-party configurer
/userdata/system/windows-party/windows-party ajouter \
  "/userdata/roms/windows/My game.wsquashfs" 2 horizontal auto
```

The library uses the full screen. Covers come from Batocera’s existing scraped media and appear above the game list at their original proportions. Navigate down from the games to **Settings**, then **Storage**. Press **Start / Options** or **F5** to launch the selected game, **Select / Share / Create** to add a game, or **HK + Start** to exit.

Source games stay in `/userdata/roms/windows`. Windows Party entries are small launchers that reuse the original games’ scraped media. Choose the runner in EmulationStation’s Windows Party options. **Auto** inherits the original Windows game’s runner.

- **Enable HIDRAW** offers Auto, Enabled and Disabled globally or per game. Auto inherits the original Windows setting. Each instance has access only to its assigned controllers.
- **MangoHud** offers the same three choices. Auto inherits the Windows or toolbox setting. An explicit choice applies to every player. PartyDeck uses the installed toolbox MangoHud runtime when available, otherwise Vulkan support depends on the layers installed on Batocera.
- **MangoHud profile** offers Standard (the default when explicitly enabled), Minimal (FPS) and Detailed (CPU/GPU, temperatures, RAM/VRAM and frame times). Each player gets separate Vulkan layer manifests for 32-bit and 64-bit games, including under UMU.

**Settings** below the library sets the default display and GPU. Games set to Auto inherit that GPU. If a display disconnects, Windows Party moves the windows to an active display and remembers the preference for reconnection. Docking or undocking repositions the windows. Internal game resolution changes on the next launch. [Display and GPU settings](docs/GLOBAL_DISPLAY_GPU.md)

**Storage** shows disk usage and lets you clean caches and logs. Saves and settings have no quota. Under **Games by size**, cleaning bottles only preserves externalized saves. Cleaning bottles and saves removes both. Either option removes saves that still reside inside the prefixes. The source game and its profile are retained.

When Wine Toolbox’s virtual controls are enabled, **HK + Select** opens the keyboard and **HK + L3** enables the mouse. **HK + Start** exits the game. Control profiles are separate for each player.

## Games in the catalogue

- Borderlands GOTY Enhanced and Borderlands 2
- Call of Duty Black Ops and Black Ops II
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

### Don’t Starve Together

When two players share a screen side by side, leave **Fullscreen** on to fill
each half. In the profile options, **Camera distance in vertical split-screen**
sets the initial distance from 100% to 160% in 10% steps. The default is 130%.
Manual zoom still works and this setting leaves horizontal split-screen unchanged.

Player 1 creates or resumes an offline world. PartyDeck makes room for the
players in the session up to the game mode’s limit. Guests wait at the menu
and join automatically once Player 1 is ready.

### Dying Light · LAN

Experimental profile for the original Dying Light (`DyingLightGame.exe`).
Select **Dying Light · LAN** in the catalogue and link your game. Private LAN
is enabled by default for two to four players.

1. Finish the prologue with each player to unlock co-op.
2. Under **Play**, select **LAN** in each window (Y on an Xbox controller).
3. Load Player 1’s campaign. In each guest’s game, pause and use **Matchmaking** to join Player 1 manually.

On the private LAN, PartyDeck handles the guest connection issue reported
for version 1.55 by [Gyom03](https://github.com/Gyom03/DL-LAN-join-fix).
When a guest tries to join Player 1 on UDP port 0 (or 9 after Wine translation),
PartyDeck uses port 20101. Discovery on port 20111 stays unchanged.
For a translated connection between two sockets on port 20101, PartyDeck
presents replies from Player 1 with the port the game originally requested.
The guest log reports `UDP 20101 -> 0 (J1 reply)` on the first translated
reply. Confirm successful joining in the game.

Your build must offer LAN mode. Lobby discovery may depend on the game
version. If an existing `NemirtingasEpicEmu.json` is found beside the game
or in `nepice_settings`, PartyDeck mounts a private copy for each LAN player.
Player 1 keeps their valid IDs. Guests receive distinct, stable IDs and may
see different progress. The original file stays intact. PartyDeck does not
install an emulator.

**Fit resolution to split screen** sets Gamescope and the player’s private
Dying Light `video.scr` to the size of each window by default. On a
1920 × 1080 display, two players get 960 × 1080 each side by side or
1920 × 540 each in a top and bottom split. Turn it off to let the game
manage its resolution.

With two players side by side on **wine-proton**, this option requests a
borderless window matching each Gamescope display. At startup PartyDeck
checks the game windows and resizes them if needed. Other runners keep
their existing display mode.

Under **Options**, set the horizontal and vertical split-screen fields of
view independently. With two players on one screen, PartyDeck uses the
matching setting at launch. **In-game setting** keeps your existing value.
Select **+0° to +50°** in 5° steps to override the additional field of view
(`ExtraGameFov`) for the session. **+0°** restores the base view. These
options also work when resolution fitting is off.

#### Vertical split HUD

For two players side by side, leave **Fit resolution to split screen**
enabled. Under **Options**, **HUD size (vertical split)** moves health,
progress and the minimap towards the top and equipment indicators towards the
bottom. Choose **100%** for repositioning alone or increase the size up to
**160%**. The default is **140%**. **Mission text (vertical split)** scales
objectives below the minimap independently from **100%** to **200%**, with
**160%** as the default.

**Text and buttons (vertical split)** adjusts interaction prompts, controller
icons, multiplayer messages and dialogue from **100%** to **200%** (default
**160%**). At **100%**, prompts keep their original size. To fit each player’s
window, tutorial and content unlock cards are capped at **160%**, and dialogue
at **165%**. Mission text keeps its own setting.

Restart the session after changing a setting. Choose **In-game setting**
for HUD size to restore both the original positions and text. The main menu,
crosshair and world markers keep their positions. Solo play, horizontal split
and grids are unchanged.

PartyDeck adapts `hud.xui` and, when available, `hud_overlay.xui` and
`menutimefreezingtutorial.xui` in a private copy of `DW/Data3.pak` for the
session. Unrecognized optional panels keep their original appearance. Look for
`Dying Light J1 HUD` and `Dying Light J2 HUD` in the logs for each result.

#### DualSense controller

Connect the controllers before starting multiplayer. Choose a mode under **Options → DualSense controller**.

- **Automatic mod** (default) enables [DyingLightScePad 4.0](https://github.com/WujekFoliarz/Dying-Light-1-DUALSENSE-MOD/releases/tag/4.0) by **WujekFoliarz** for each player assigned a detected USB or Bluetooth DualSense or DualSense Edge. Other players keep their settings. Speaker audio and audio-based haptics require USB and a compatible runner.
- **Xbox compatibility (XInput)** creates a virtual Xbox 360 controller per DualSense. Each player’s game sees only its own virtual pad. PartyDeck also passes input directly to the first XInput slot in that player's game. If the game already includes a matching XInput DLL, PartyDeck keeps it and uses the virtual controller alone. Try this if menus do not respond or buttons trigger the wrong actions. Expect Xbox prompts, no vibration and no adaptive triggers. If `uinput` is unavailable, PartyDeck asks the runner to handle conversion.
- **Batocera setting** keeps the runner’s usual behaviour.

On the first compatible launch, PartyDeck downloads the 31 MB ZIP from the [PartyDeck mirror](https://github.com/Thomson67/partydeck-dependencies/releases/tag/DyingLightScePad-v4.0) and falls back to the author's repository if necessary. It verifies the [SHA-256 digest](https://github.com/Thomson67/partydeck-dependencies/blob/main/externes/DyingLightScePad-4.0.json) before starting the private LAN. WujekFoliarz granted permission to redistribute the mod. Exported packs also include the credits. Later sessions can use the offline cache. If the download fails or HIDRAW is inaccessible, PartyDeck requests XInput. A conflicting `version.dll` beside the game prevents the mod from loading. Original files stay intact.

### Element TD 2 · Pad2Key

Choose this profile in the catalogue. Gamescope pairs each controller with
a virtual mouse and keyboard dedicated to its window. Both sticks move the
same cursor. To play with one controller and a physical keyboard, enable
**Allow keyboard/mouse as a player** in **Session** and select
**Keyboard/mouse · P2** under **Input assignment**.

In **Session** or **Options**, select **CONTROLS** at the bottom right or
press **F1**. From the first setting, press **Up** then **A** to open the
guide. Use **Left / Right** or **LB / RB** to switch between the standard
controls and the LB shortcuts. Press **B** or **Escape** to go back without
losing unsaved changes.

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
