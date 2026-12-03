/* Re-enumerate the private Wine monitor before starting Borderlands. */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

static int read_dimension(const char *arg)
{
    char *end;
    long value = strtol(arg, &end, 10);
    return *arg && !*end && value >= 64 && value <= 32768 ? (int)value : 0;
}

static BOOL read_mode(DWORD index, DEVMODEW *mode)
{
    *mode = (DEVMODEW){.dmSize = sizeof(DEVMODEW)};
    return EnumDisplaySettingsW(NULL, index, mode);
}

static BOOL find_mode(DWORD width, DWORD height, DWORD preferred_hz, DEVMODEW *selected)
{
    DEVMODEW mode = {.dmSize = sizeof(DEVMODEW)};
    BOOL found = FALSE;
    for (DWORD i = 0; read_mode(i, &mode); ++i) {
        if (mode.dmPelsWidth != width || mode.dmPelsHeight != height || mode.dmBitsPerPel != 32)
            continue;
        if (!found || mode.dmDisplayFrequency == preferred_hz) *selected = mode;
        found = TRUE;
        if (mode.dmDisplayFrequency == preferred_hz) break;
    }
    return found;
}

int main(int argc, char **argv)
{
    if (argc != 3) return 1;
    DWORD width = read_dimension(argv[1]), height = read_dimension(argv[2]);
    if (!width || !height || width >= height || GetSystemMetrics(SM_CMONITORS) != 1) return 1;

    DEVMODEW current = {.dmSize = sizeof(DEVMODEW)}, target = {.dmSize = sizeof(DEVMODEW)};
    if (!read_mode(ENUM_CURRENT_SETTINGS, &current)) return 1;
    BOOL listed = find_mode(width, height, current.dmDisplayFrequency, &target);
    printf("Borderlands Win32: %lux%lu, target %lux%lu, listed=%d",
           current.dmPelsWidth, current.dmPelsHeight, width, height, listed);

    if (!listed) {
        /* Wine refreshes its shared display cache on a successful mode reset.
           This process has EmulateModelist=Y so it reads the XRandR modes. */
        LONG result = ChangeDisplaySettingsExW(NULL, NULL, NULL, 0, NULL);
        listed = find_mode(width, height, current.dmDisplayFrequency, &target);
        printf(", reset=%ld, listed=%d", result, listed);
    }
    if (listed && read_mode(ENUM_CURRENT_SETTINGS, &current) &&
        (current.dmPelsWidth != width || current.dmPelsHeight != height)) {
        LONG result = ChangeDisplaySettingsExW(NULL, &target, NULL, 0, NULL);
        printf(", select=%ld", result);
    }
    BOOL measured = read_mode(ENUM_CURRENT_SETTINGS, &current);
    if (measured) printf(", current=%lux%lu", current.dmPelsWidth, current.dmPelsHeight);
    putchar('\n');
    return measured && listed && current.dmPelsWidth == width && current.dmPelsHeight == height ? 0 : 1;
}
