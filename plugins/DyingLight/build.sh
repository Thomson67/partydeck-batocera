#!/usr/bin/env bash
# Build from source with GCC on x86-64 Linux and Zig 0.13.0 for Windows.
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

cc -O2 -Wall -Wextra -Werror -fPIC -shared -Wl,-z,relro,-z,now -s \
    lan-join.c -o "$work/lan-join.so" -Wl,--no-as-needed -l:libdl.so.2

# The only Windows dependency is KERNEL32. Export by ordinal and by name
# for clients using either XInput 1.3 or 1.4.
printf '%s\n' 'LIBRARY KERNEL32.dll' EXPORTS AcquireSRWLockExclusive \
    ReleaseSRWLockExclusive GetModuleFileNameW CreateFileW CreateFileMappingW \
    MapViewOfFile UnmapViewOfFile CloseHandle InitOnceExecuteOnce > "$work/kernel32.def"
zig dlltool -m i386:x86-64 -d "$work/kernel32.def" -l "$work/kernel32.lib"
zig cc -target x86_64-windows-gnu -std=c11 -Oz -Wall -Wextra -Werror \
    -fno-stack-protector -c xinput.c -o "$work/pad.obj"
zig lld-link /dll /entry:DllMain /nodefaultlib /timestamp:0 /noimplib \
    /def:xinput.def "$work/pad.obj" "$work/kernel32.lib" /out:"$work/pad.dll"
install -m 0644 "$work/lan-join.so" "$work/pad.dll" .
