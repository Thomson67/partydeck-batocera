// Win32 unit test. No game files, kernel NAT or network connection required.
// zig cc -target x86-windows-gnu -O2 tests/check_nfsmw_race.c -lws2_32 -luser32 -ladvapi32 -o race-test.exe
#define WIN32_LEAN_AND_MEAN
#undef NDEBUG
#include <winsock2.h>
#include <assert.h>

static int local_port = 3658, socket_type = SOCK_DGRAM;
static int WSAAPI local_name(SOCKET s, struct sockaddr *address, int *size)
{
    (void)s;
    struct sockaddr_in local = {0};
    local.sin_family = AF_INET;
    local.sin_port = htons(local_port);
    assert(*size == sizeof(local));
    memcpy(address, &local, sizeof(local));
    return 0;
}

static int WSAAPI local_type(SOCKET s, int level, int name, char *out, int *size)
{
    (void)s;
    assert(level == SOL_SOCKET && name == SO_TYPE && *size == sizeof(socket_type));
    memcpy(out, &socket_type, sizeof(socket_type));
    return 0;
}

#define getsockname local_name
#define getsockopt local_type
#include "../plugins/NFSMW/launch.c"

static struct sockaddr_in wire;
static int send_result = 1;

static int WSAAPI connect_stub(SOCKET s, const struct sockaddr *address, int size)
{
    assert(s == 41 && size == sizeof(wire));
    memcpy(&wire, address, sizeof(wire));
    return 0;
}

static void check_connect(uint32_t ip, int port, uint32_t expected)
{
    struct sockaddr_in dest = {0};
    dest.sin_family = AF_INET;
    dest.sin_addr.s_addr = htonl(ip);
    dest.sin_port = htons(port);
    assert(connect_lan_peer(41, (struct sockaddr *)&dest, sizeof(dest)) == 0);
    assert(wire.sin_addr.s_addr == htonl(expected) && wire.sin_port == dest.sin_port);
    assert(dest.sin_addr.s_addr == htonl(ip));
}

static int WSAAPI transmit(SOCKET s, const char *data, int length, int flags,
                           const struct sockaddr *address, int size)
{
    assert(s == 42 && length == 1 && *data == 'x' && !flags && size == sizeof(wire));
    memcpy(&wire, address, sizeof(wire));
    return send_result;
}

static int WSAAPI receive(SOCKET s, char *data, int length, int flags, struct sockaddr *address, int *size)
{
    (void)s;
    assert(length == 1 && !flags && *size == sizeof(wire));
    *data = 'y';
    memcpy(address, &wire, sizeof(wire));
    return 1;
}

static void outgoing(uint32_t ip, int port, uint32_t expected)
{
    struct sockaddr_in dest = {0};
    dest.sin_family = AF_INET;
    dest.sin_addr.s_addr = htonl(ip);
    dest.sin_port = htons(port);
    assert(send_race(42, "x", 1, 0, (struct sockaddr *)&dest, sizeof(dest)) == send_result);
    assert(wire.sin_addr.s_addr == htonl(expected) && wire.sin_port == dest.sin_port);
    assert(dest.sin_addr.s_addr == htonl(ip));
}

static void incoming(SOCKET s, uint32_t ip, int port, uint32_t expected)
{
    struct sockaddr_in from;
    int size = sizeof(from);
    char data;
    wire.sin_addr.s_addr = htonl(ip);
    wire.sin_port = htons(port);
    assert(receive_race(s, &data, 1, 0, (struct sockaddr *)&from, &size) == 1);
    assert(from.sin_addr.s_addr == htonl(expected) && from.sin_port == wire.sin_port && data == 'y');
}

int main(void)
{
    const uint32_t host = 0xc0a8f70b, other = 0xc0a8f70d, loop = INADDR_LOOPBACK;
    game_connect = connect_stub;
    game_sendto = transmit;
    game_recvfrom = receive;
    local_lan_player = 11;
    socket_type = SOCK_STREAM;
    check_connect(loop, 9900, host);
    check_connect(loop, 9901, loop);
    check_connect(other, 9900, other);
    socket_type = SOCK_DGRAM;
    check_connect(loop, 9900, loop);
    outgoing(loop, 3658, loop);
    local_lan_player = 12;
    outgoing(loop, 3658, loop);
    atomic_store(&joined_lan_player, 11);
    socket_type = SOCK_STREAM;
    check_connect(loop, 9900, host);
    socket_type = SOCK_DGRAM;
    outgoing(loop, 47555, loop);
    local_port = 47555;
    outgoing(loop, 3658, loop);
    local_port = 3658;
    socket_type = SOCK_STREAM;
    outgoing(loop, 3658, loop);
    socket_type = SOCK_DGRAM;
    send_result = SOCKET_ERROR;
    outgoing(loop, 3658, host);
    incoming(42, host, 3658, host);
    send_result = 1;
    outgoing(host, 3658, host);
    incoming(42, host, 3658, host);
    outgoing(loop, 3658, host);
    outgoing(host, 3658, host);  // A second probe can precede the answer.
    outgoing(other, 3658, other);
    incoming(42, other, 3658, other);
    incoming(43, host, 3658, host);
    incoming(42, host, 47555, host);
    incoming(42, host, 3658, loop);
    return 0;
}
