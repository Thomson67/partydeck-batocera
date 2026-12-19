/*
 * Dying Light (2015) LAN join workaround for Wine, x86-64.
 * Port mismatch documented by Gyom03, https://github.com/Gyom03/DL-LAN-join-fix
 * Independent Linux implementation. Installed only for isolated guests.
 * cc -O2 -Wall -Wextra -Werror -fPIC -shared -Wl,-z,relro,-z,now -s \
 *     lan-join.c -o lan-join.so -Wl,--no-as-needed -l:libdl.so.2
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>

/* Also work inside older x86-64 Steam Linux runtimes. */
__asm__(".symver dlsym,dlsym@GLIBC_2.2.5");

static ssize_t (*next_sendmsg)(int, const struct msghdr *, int);
static ssize_t (*next_sendto)(int, const void *, size_t, int, const struct sockaddr *, socklen_t);
static ssize_t (*next_recvmsg)(int, struct msghdr *, int);
static ssize_t (*next_recvfrom)(int, void *, size_t, int, struct sockaddr *, socklen_t *);
static int guest;
static int host_discovery;
static int diagnostics;
static unsigned host = 1;
static in_addr_t host_ip;
static atomic_flag discovery = ATOMIC_FLAG_INIT;
static atomic_flag received = ATOMIC_FLAG_INIT;
static atomic_flag direct = ATOMIC_FLAG_INIT;
static atomic_flag corrected = ATOMIC_FLAG_INIT;
static atomic_flag returned = ATOMIC_FLAG_INIT;
static _Atomic uint64_t translated;

__attribute__((constructor))
static void setup(void)
{
    next_sendmsg = dlsym(RTLD_NEXT, "sendmsg");
    next_sendto = dlsym(RTLD_NEXT, "sendto");
    next_recvmsg = dlsym(RTLD_NEXT, "recvmsg");
    next_recvfrom = dlsym(RTLD_NEXT, "recvfrom");
    const char *debug = getenv("PARTYDECK_DYING_DEBUG");
    diagnostics = debug && !strcmp(debug, "1");
    const char *ip = getenv("PARTYDECK_PRIVATE_LAN_IP");
    const char *selected = getenv("PARTYDECK_DYING_HOST");
    if (selected) {
        if (*selected < '1' || *selected > '4' || selected[1]) return;
        host = *selected - '0';
    }
    host_ip = htonl(0xc0a8f70aU + host);
    struct in_addr addr;
    if (ip && inet_pton(AF_INET, ip, &addr) == 1) {
        unsigned offset = ntohl(addr.s_addr) - 0xc0a8f70aU; /* 192.168.247.10 */
        if (offset >= 1 && offset <= 4 && offset != host) guest = offset;
    }
    const char *automatic = getenv("PARTYDECK_DYING_AUTO_JOIN");
    const char *count = getenv("PARTYDECK_SESSION_PLAYERS");
    if (guest && automatic && !strcmp(automatic, "1") && count &&
        (!strcmp(count, "3") || !strcmp(count, "4"))) {
        unsigned total = *count - '0';
        host_discovery = host <= total && (unsigned)guest <= total;
    }
}

static void report(atomic_flag *seen, unsigned port, const char *action)
{
    if (!diagnostics || atomic_flag_test_and_set(seen)) return;
    if (seen == &discovery)
        fprintf(stderr, "PartyDeck Dying Light J%d LAN: UDP %u discovery\n", guest, port);
    else
        fprintf(stderr, "PartyDeck Dying Light J%d LAN: UDP %u %s (J%u%s)\n",
                guest, port, action, host, seen == &returned ? " reply" : "");
}

/* Wine may duplicate or recycle the Unix fd. Match the actual socket,
 * not its descriptor number. There is one game socket per guest. */
static uint64_t game_socket(int fd)
{
    struct sockaddr_in local;
    socklen_t n = sizeof(local);
    if (getsockname(fd, (struct sockaddr *)&local, &n) || n != sizeof(local) ||
        local.sin_family != AF_INET || local.sin_port != htons(20101)) return 0;
    uint64_t id = 0;
    n = sizeof(id);
    return getsockopt(fd, SOL_SOCKET, SO_COOKIE, &id, &n) ? 0 : id;
}

/* Never modify the game's sockaddr. Only the chosen host on the isolated PartyDeck subnet
 * can be a target. Wine's ntdll/unix/socket.c can substitute discard (9)
 * for a zero destination port before calling sendmsg on Linux. */
static int redirect(int fd, const void *address, socklen_t len, struct sockaddr_in *dest)
{
    if (!guest || !address || len != sizeof(*dest)) return 0;
    memcpy(dest, address, sizeof(*dest));
    if (dest->sin_family != AF_INET) return 0;
    unsigned port = ntohs(dest->sin_port);
    /* Quick Join does not present a host picker. Keep guests from
     * advertising their own campaigns to each other during discovery. */
    if (port == 20111) {
        if (!host_discovery || (dest->sin_addr.s_addr != htonl(INADDR_BROADCAST) &&
                                dest->sin_addr.s_addr != htonl(0xc0a8f7ffU))) return 0;
        int protocol;
        socklen_t size = sizeof(protocol);
        if (getsockopt(fd, SOL_SOCKET, SO_PROTOCOL, &protocol, &size) || protocol != IPPROTO_UDP)
            return 0;
        dest->sin_addr.s_addr = host_ip;
        return 1;
    }
    if (dest->sin_addr.s_addr != host_ip) return 0;
    if (port == 20101) {
        uint64_t previous = atomic_load(&translated);
        if (previous && game_socket(fd) == previous)
            atomic_compare_exchange_strong(&translated, &previous, 0);
        report(&direct, port, "direct");
        return 0;
    }
    if (port != 0 && port != 9) return 0;
    int protocol;
    socklen_t size = sizeof(protocol);
    if (getsockopt(fd, SOL_SOCKET, SO_PROTOCOL, &protocol, &size) || protocol != IPPROTO_UDP)
        return 0;
    uint64_t id = game_socket(fd);
    if (id) atomic_store(&translated, id);
    dest->sin_port = htons(20101);
    report(&corrected, port, "-> 20101");
    return 1;
}

static ssize_t sent(ssize_t n, const struct sockaddr_in *dest)
{
    if (diagnostics && n >= 0 && guest && dest->sin_family == AF_INET && dest->sin_port == htons(20111)) {
        int saved = errno;
        report(&discovery, 20111, "discovery");
        errno = saved;
    }
    return n;
}

ssize_t sendmsg(int fd, const struct msghdr *msg, int flags)
{
    int saved = errno;
    struct sockaddr_in dest = {0};
    struct msghdr copy;
    if (msg && redirect(fd, msg->msg_name, msg->msg_namelen, &dest)) {
        copy = *msg;
        copy.msg_name = &dest;
        msg = &copy;
    }
    errno = saved;
    return sent(next_sendmsg(fd, msg, flags), &dest);
}

ssize_t sendto(int fd, const void *buf, size_t size, int flags,
               const struct sockaddr *addr, socklen_t len)
{
    int saved = errno;
    struct sockaddr_in dest = {0};
    if (redirect(fd, addr, len, &dest)) addr = (const struct sockaddr *)&dest;
    errno = saved;
    return sent(next_sendto(fd, buf, size, flags, addr, len), &dest);
}

/* Pair the outbound translation with the address the Windows client used.
 * Keep packets, source port on the wire and discovery traffic unchanged. */
static void reply(int fd, void *address, socklen_t len)
{
    if (!guest || !address || len != sizeof(struct sockaddr_in)) return;
    struct sockaddr_in peer;
    memcpy(&peer, address, sizeof(peer));
    if (peer.sin_family != AF_INET || peer.sin_addr.s_addr != host_ip) return;
    /* A bound socket does not prove that the chosen host is visible.
     * Report just the first datagram from its discovery port, unchanged. */
    if (peer.sin_port == htons(20111)) {
        report(&received, 20111, "received from host");
        return;
    }
    uint64_t id = atomic_load(&translated);
    if (!id || peer.sin_port != htons(20101) || game_socket(fd) != id) return;
    peer.sin_port = 0;
    memcpy(address, &peer, sizeof(peer));
    report(&returned, 20101, "-> 0");
}

ssize_t recvmsg(int fd, struct msghdr *msg, int flags)
{
    socklen_t space = guest && msg ? msg->msg_namelen : 0;
    ssize_t n = next_recvmsg(fd, msg, flags);
    int saved = errno;
    if (n >= 0 && space >= sizeof(struct sockaddr_in))
        reply(fd, msg->msg_name, msg->msg_namelen);
    errno = saved;
    return n;
}

ssize_t recvfrom(int fd, void *buf, size_t size, int flags,
                 struct sockaddr *addr, socklen_t *len)
{
    socklen_t space = guest && addr && len ? *len : 0;
    ssize_t n = next_recvfrom(fd, buf, size, flags, addr, len);
    int saved = errno;
    if (n >= 0 && space >= sizeof(struct sockaddr_in)) reply(fd, addr, *len);
    errno = saved;
    return n;
}
