// Win32 unit test for the no-NAT backend. No game installation or network needed.
// zig cc -target x86-windows-gnu -O2 tests/check_nfsu2_network.c -lws2_32 -o u2-test.exe
#define WIN32_LEAN_AND_MEAN
#undef NDEBUG
#include <winsock2.h>
#include <assert.h>

static int port = 3658;
static int WSAAPI bound_address(SOCKET s, struct sockaddr *address, int *size)
{
    struct sockaddr_in local = {0};
    assert(s == 42 && *size == sizeof(local));
    local.sin_family = AF_INET;
    local.sin_port = htons(port);
    memcpy(address, &local, sizeof(local));
    return 0;
}

static int WSAAPI type_of_socket(SOCKET s, int level, int name, char *out, int *size)
{
    int kind = s == 41 ? SOCK_STREAM : SOCK_DGRAM;
    assert(level == SOL_SOCKET && name == SO_TYPE && *size == sizeof(kind));
    memcpy(out, &kind, sizeof(kind));
    return 0;
}

#define getsockname bound_address
#define getsockopt type_of_socket
#include "../plugins/NFSU2/lobby.c"

static struct sockaddr_in wire;
static int WSAAPI dial(SOCKET s, const struct sockaddr *address, int size)
{
    assert(s == 41 && size == sizeof(wire));
    memcpy(&wire, address, sizeof(wire));
    return 0;
}

static int WSAAPI send_packet(SOCKET s, const char *data, int length, int options,
                              const struct sockaddr *address, int size)
{
    assert(s == 42 && length == 1 && *data == 'x' && !options && size == sizeof(wire));
    memcpy(&wire, address, sizeof(wire));
    return 1;
}

static int WSAAPI reply(SOCKET s, char *data, int length, int options, struct sockaddr *address, int *size)
{
    assert((s == 42 || s == 43) && length == 1 && !options && *size == sizeof(wire));
    *data = 'y';
    memcpy(address, &wire, sizeof(wire));
    return 1;
}

static void send_to(uint32_t ip, int dest_port, uint32_t expected, int expected_port)
{
    struct sockaddr_in dest = {0};
    dest.sin_family = AF_INET;
    dest.sin_addr.s_addr = htonl(ip);
    dest.sin_port = htons(dest_port);
    if (dest_port == 9900 || dest_port == 9901)
        assert(connect_server(41, (struct sockaddr *)&dest, sizeof(dest)) == 0);
    else
        assert(send_race(42, "x", 1, 0, (struct sockaddr *)&dest, sizeof(dest)) == 1);
    assert(wire.sin_addr.s_addr == htonl(expected) && wire.sin_port == htons(expected_port));
    assert(dest.sin_addr.s_addr == htonl(ip) && dest.sin_port == htons(dest_port));
}

static void receive_from(SOCKET s, uint32_t ip, uint32_t expected)
{
    struct sockaddr_in source;
    int size = sizeof(source);
    char data;
    wire.sin_addr.s_addr = htonl(ip);
    wire.sin_port = htons(3658);
    assert(receive_race(s, &data, 1, 0, (struct sockaddr *)&source, &size) == 1);
    assert(source.sin_addr.s_addr == htonl(expected) && source.sin_port == wire.sin_port && data == 'y');
}

int main(void)
{
    const uint32_t loop = INADDR_LOOPBACK, j1 = FIRST_PLAYER_IP, j2 = j1 + 1, j3 = j1 + 2;
    original_connect = dial;
    original_send = send_packet;
    original_receive = reply;
    local_index = 1;
    peer_count = 2;
    send_to(loop, 3658, loop, 3658);
    send_to(j1, 9900, j1, 9900);    // Search relay disabled.
    receive_from(42, j1, j1);
    port = 3657;
    send_to(loop, 3658, loop, 3658);
    port = 3658;
    send_to(loop, 47555, loop, 47555);
    send_to(loop, 3658, j1, 3658);
    send_to(j3, 3658, j3, 3658);
    receive_from(43, j1, j1);
    receive_from(42, j3, j3);
    receive_from(42, j1, loop);
    for (unsigned i = 0; i <= peer_count; ++i)
        relay_ports[i] = 42000 + i;
    send_to(j3, 9900, loop, 42002);  // Manual server change.
    receive_from(42, j1, j1);
    receive_from(42, j3, j3);
    send_to(j1, 9901, j1, 9901);
    send_to(j3 + 1, 9900, j3 + 1, 9900);
    send_to(loop, 3658, j3, 3658);
    receive_from(42, j3, loop);
    send_to(j2, 9900, loop, 42001);  // Local server.
    send_to(loop, 3658, loop, 3658);
    receive_from(42, j3, j3);
    return 0;
}
