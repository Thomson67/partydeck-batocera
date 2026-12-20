/* Private LAN for SPEED2 1.2 on Batocera kernels without an iptables NAT
 * table. Only the player's game imports are involved. The local server,
 * other applications and direct links between drivers keep their sockets. */
#define FIRST_PLAYER_IP 0xc0a8f70bu
#define RACE_PORT 3658
#define SERVER_PORT 9900
static uint16_t relay_ports[MAX_PEERS + 1];
static unsigned local_index;
static atomic_uint remote_host;
static atomic_uint race_socket = INVALID_SOCKET;

static int (WSAAPI *original_connect)(SOCKET, const struct sockaddr *, int);
static int (WSAAPI *original_send)(SOCKET, const char *, int, int, const struct sockaddr *, int);
static int (WSAAPI *original_receive)(SOCKET, char *, int, int, struct sockaddr *, int *);

static BOOL socket_type(SOCKET s, int expected)
{
    int type, length = sizeof(type);
    return !getsockopt(s, SOL_SOCKET, SO_TYPE, (char *)&type, &length) &&
           length == sizeof(type) && type == expected;
}

static int WSAAPI connect_server(SOCKET s, const struct sockaddr *address, int size)
{
    struct sockaddr_in target;
    if (size != sizeof(target) || !read_game((uintptr_t)address, &target, sizeof(target)) ||
        target.sin_family != AF_INET || target.sin_port != htons(SERVER_PORT) ||
        !socket_type(s, SOCK_STREAM))
        return original_connect(s, address, size);

    uint32_t ip = ntohl(target.sin_addr.s_addr);
    if (ip == INADDR_LOOPBACK) {
        if (U8(LAN_HOST))
            ip = FIRST_PLAYER_IP + local_index;
        else {
            for (unsigned i = 0; i < peer_count; ++i)
                if (!lstrcmpA((const char *)LAN_ADDRESS, peers[i].address))
                    ip = peers[i].ip;
        }
    }
    unsigned index = ip - FIRST_PLAYER_IP;
    if (index > peer_count)
        return original_connect(s, address, size);
    /* A nonblocking connect can return WSAEWOULDBLOCK. Remember the
     * destination now and avoid any Winsock calls after connect. */
    unsigned host = index == local_index ? 0 : ip;
    if (atomic_exchange(&remote_host, host) != host)
        atomic_store(&race_socket, INVALID_SOCKET);
    if (relay_ports[index]) {
        target.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        target.sin_port = htons(relay_ports[index]);
    } else {
        target.sin_addr.s_addr = htonl(ip);
    }
    return original_connect(s, (const struct sockaddr *)&target, size);
}

static int WSAAPI send_race(SOCKET s, const char *data, int length, int options,
                            const struct sockaddr *address, int size)
{
    unsigned host = atomic_load(&remote_host);
    struct sockaddr_in target, local;
    int bytes = sizeof(local);
    if (!host || size != sizeof(target) || !read_game((uintptr_t)address, &target, sizeof(target)) ||
        target.sin_family != AF_INET || target.sin_port != htons(RACE_PORT) ||
        target.sin_addr.s_addr != htonl(INADDR_LOOPBACK) ||
        getsockname(s, (struct sockaddr *)&local, &bytes) || bytes != sizeof(local) ||
        local.sin_family != AF_INET || local.sin_port != htons(RACE_PORT) || !socket_type(s, SOCK_DGRAM))
        return original_send(s, data, length, options, address, size);

    target.sin_addr.s_addr = htonl(host);
    int sent = original_send(s, data, length, options, (const struct sockaddr *)&target, size);
    if (sent != SOCKET_ERROR && atomic_load(&remote_host) == host)
        atomic_store(&race_socket, s);
    return sent;
}

static int WSAAPI receive_race(SOCKET s, char *data, int length, int options,
                               struct sockaddr *address, int *size)
{
    int result = original_receive(s, data, length, options, address, size);
    if (result == SOCKET_ERROR || !address || !size || *size < (int)sizeof(struct sockaddr_in))
        return result;
    struct sockaddr_in *source = (struct sockaddr_in *)address;
    unsigned host = atomic_load(&remote_host);
    if (host && s == atomic_load(&race_socket) && source->sin_family == AF_INET &&
        source->sin_port == htons(RACE_PORT) && source->sin_addr.s_addr == htonl(host))
        source->sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    return result;
}

/* Require all three original Winsock entries in the same import descriptor,
 * including games using ordinals. Leave a modified or partial table alone. */
static BOOL route_imports(HMODULE library, DWORD rva, DWORD image_size)
{
    uintptr_t original[] = {(uintptr_t)GetProcAddress(library, "connect"),
                            (uintptr_t)GetProcAddress(library, "sendto"),
                            (uintptr_t)GetProcAddress(library, "recvfrom")};
    uintptr_t replacement[] = {(uintptr_t)connect_server, (uintptr_t)send_race, (uintptr_t)receive_race};
    uintptr_t *slots[3] = {0};
    for (unsigned i = 0; ; ++i, rva += 4) {
        uintptr_t entry;
        if (i >= 512 || (rva & 3) || rva > image_size - 4 || !read_game(BASE + rva, &entry, 4))
            return FALSE;
        if (!entry)
            break;
        for (unsigned n = 0; n < 3; ++n) {
            if (entry == original[n]) {
                if (slots[n])
                    return FALSE;
                slots[n] = (uintptr_t *)(BASE + rva);
            }
        }
    }
    DWORD protection[3], previous;
    unsigned count = 0;
    while (count < 3 && slots[count] &&
           VirtualProtect(slots[count], 4, PAGE_READWRITE, &protection[count]))
        ++count;
    BOOL ready = count == 3;
    if (ready) {
        original_connect = (void *)original[0];
        original_send = (void *)original[1];
        original_receive = (void *)original[2];
        for (unsigned i = 0; i < 3; ++i)
            *slots[i] = replacement[i];
    }
    while (count) {
        --count;
        VirtualProtect(slots[count], 4, protection[count], &previous);
    }
    return ready;
}

static BOOL install_network(void)
{
    char address[16];
    DWORD length = GetEnvironmentVariableA("PARTYDECK_PRIVATE_LAN_IP", address, sizeof(address));
    local_index = player_name[1] - '1';
    if (!length || length >= sizeof(address) || local_index > peer_count ||
        parse_address(address) != FIRST_PLAYER_IP + local_index)
        return FALSE;
    for (unsigned i = 0; i <= MAX_PEERS; ++i) {
        if (i <= peer_count && i != local_index &&
            peers[i - (i > local_index)].ip != FIRST_PLAYER_IP + i)
            return FALSE;
        if (i <= peer_count && relay_ports[0]) {
            if (relay_ports[i] < 1024 || relay_ports[i] == SERVER_PORT)
                return FALSE;
            for (unsigned j = 0; j < i; ++j)
                if (relay_ports[i] == relay_ports[j])
                    return FALSE;
        } else if (relay_ports[i])
            return FALSE;
    }
    const IMAGE_DOS_HEADER *dos = (void *)BASE;
    const IMAGE_NT_HEADERS32 *pe = (void *)(BASE + dos->e_lfanew);
    DWORD size = pe->OptionalHeader.SizeOfImage;
    if (size > 0x1000000u || pe->OptionalHeader.NumberOfRvaAndSizes <= IMAGE_DIRECTORY_ENTRY_IMPORT)
        return FALSE;
    IMAGE_DATA_DIRECTORY table = pe->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (!table.VirtualAddress || table.VirtualAddress >= size || table.Size > size - table.VirtualAddress)
        return FALSE;
    for (unsigned i = 0; i < table.Size / sizeof(IMAGE_IMPORT_DESCRIPTOR) && i < 128; ++i) {
        IMAGE_IMPORT_DESCRIPTOR item;
        char name[16];
        if (!read_game(BASE + table.VirtualAddress + i * sizeof(item), &item, sizeof(item)) ||
            !item.Name || !item.FirstThunk || item.Name > size - sizeof(name) ||
            !read_game(BASE + item.Name, name, sizeof(name)))
            return FALSE;
        name[sizeof(name) - 1] = 0;
        if (!lstrcmpiA(name, "wsock32.dll") || !lstrcmpiA(name, "ws2_32.dll")) {
            HMODULE library = GetModuleHandleA(name);
            if (library && route_imports(library, item.FirstThunk, size))
                return TRUE;
        }
    }
    return FALSE;
}
