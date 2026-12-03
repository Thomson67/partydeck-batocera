# Borderlands GOTY Enhanced SDK compatibility

These two Windows x64 DLLs are built from [Willow1 Mod Manager v2.3](https://github.com/bl-sdk/willow1-mod-manager/tree/7a4e357332574f821178d725df66f7c7aab22248) and its pinned submodules. The [UnrealSDK source](https://github.com/bl-sdk/unrealsdk/tree/b1852aa440277afcce8a13566b5487aeae5a7ae9) is modified by [startup-package.patch](startup-package.patch). The patch leaves the optional package hooks inactive unless `unrealsdk.bypass_startup_file` is enabled. It also calls the game's native functions through raw Windows x64 pointers, matching the layout of the game's function table.

Build with Python, CMake, Ninja and [LLVM-MinGW 20261202 UCRT x86_64](https://github.com/mstorsjo/llvm-mingw/releases/tag/20261202). Put the toolchain's `bin` on `PATH`, then build from a recursive checkout of the upstream tag.

```bash
git -C libs/pyunrealsdk/libs/unrealsdk apply --unidiff-zero /path/to/startup-package.patch
git -C libs/pyunrealsdk apply --unidiff-zero /path/to/python-build.patch
cmake --preset llvm-mingw64-release
cmake --build out/build/llvm-mingw64-release --target pyunrealsdk
```

The targets produce `unrealsdk.dll` and `pyunrealsdk.dll`. Strip debug symbols with `llvm-strip --strip-debug` and compress each DLL with `gzip -n -9` for packaging. PartyDeck obtains the loader, Python runtime and Python modules from the official v2.3 archive.

The separate `partydeck-goty-display.exe` uses Win32 display APIs on the player's private monitor before the game starts. It checks the current and enumerated modes and refreshes the Wine mode list if the requested portrait size is missing. Build from this directory with the same LLVM-MinGW toolchain.

```bash
x86_64-w64-mingw32-clang -std=c11 -Os -Wall -Wextra -Werror -s -Wl,--no-insert-timestamp portrait-display.c -luser32 -o partydeck-goty-display.exe
```
