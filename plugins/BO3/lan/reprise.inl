// Local Splitscreen 2.8.0, BOIII 3.1.0, PartyDeck LAN host 3+1 only.
// Check on controller updates after a pair, and at SetAllUsedActive.
// All access, including the snapshot, is on the game's own thread.
namespace pd_trio
{
    struct Route
    {
        uint32_t address;
        uint16_t port, padding;
        int32_t type, local;
    };
    static_assert(sizeof(Route) == 16);
    constexpr int loopback = 2, raw_ip = 3;
    constexpr size_t info = 0x410 + 0xd0; // ActiveClient: mutable + fixed
    constexpr size_t game = info + 0x20; // SessionInfo[GAME]

    struct Place
    {
        uint64_t id = 0;
        uint8_t* active = nullptr;
        Route party{}, match{};
    };

    // The local controller, GAME row and its active record must all agree.
    // No remembered pointer is ever dereferenced on a subsequent map.
    bool read_place(const size_t session, const int i, Place& out)
    {
        const auto row = session + session_clients_offset + i * session_client_stride;
        const auto* client = reinterpret_cast<const uint64_t*>(row);
        if (!readable(client, 16) || !client[0] || !client[1] || !controller_seated(i)) return false;
        const auto get_id = reinterpret_cast<uint64_t (*)(int)>(base() + live_user_get_xuid_rva);
        if (client[0] != get_id(i)) return false;
        const auto seat = base() + signin_new_base + size_t(i) * signin_stride;
        if (*reinterpret_cast<const int*>(seat + cgs_controller_index) != i
            || *reinterpret_cast<const int*>(seat + cgs_network_id) != i) return false;
        out.id = client[0];
        auto* p = reinterpret_cast<uint8_t*>(client[1]);
        if (!readable(p, game + 20) || *reinterpret_cast<const uint64_t*>(p + 0x410) != out.id
            || p[info] != 1 || p[game] != 1) return false;
        out.active = p;
        std::memcpy(&out.party, p + info + 4, sizeof(Route));
        std::memcpy(&out.match, p + game + 4, sizeof(Route));
        return out.party.type == loopback && out.party.port == i && out.party.local == i;
    }

    struct Previous
    {
        uint64_t ids[3]{};
        Route route{};
        bool pair = false;
        int repairs = 0;
    };

    void prepare(bool launching)
    {
        static Previous last{};
        if (!signin_relocated || !raise_local_client_count
            || (!launching && (!last.pair || last.repairs >= 2))) return;
        const auto seats = seat_bits();
        if (!launching && seats != 7) return;
        if ((seats != 3 && seats != 7) || !offline_lobby_ready_for_player3()
            || !engine_bytes_match(lobby_host_is_host_rva, lobby_host_is_host_bytes)
            || !reinterpret_cast<bool (*)(int)>(base() + lobby_host_is_host_rva)(game_lobby_type))
            return;
        const auto session = base() + lobby_pool_rva + game_lobby_index * lobby_pool_stride;
        const auto host = reinterpret_cast<void* (*)(int)>(base() + lobby_get_session_rva);
        if (reinterpret_cast<size_t>(host(game_lobby_type)) != session) return;
        const auto* tail = reinterpret_cast<const uint64_t*>(session + session_clients_offset + 3 * session_client_stride);
        if (!readable(tail, sizeof(*tail)) || *tail) return;
        Place a, b, c;
        if (!read_place(session, 0, a) || !read_place(session, 1, b) || a.id == b.id
            || a.match.type != loopback || b.match.type != loopback
            || a.match.port != 0 || b.match.port != 1 || a.match.local != 0 || b.match.local != 1) return;
        const bool same_pair = last.ids[0] == a.id && last.ids[1] == b.id;
        if (seats == 3)
        {
            const auto* third = reinterpret_cast<const uint64_t*>(session + session_clients_offset + 2 * session_client_stride);
            last.pair = same_pair && readable(third, sizeof(*third)) && !*third;
            last.repairs = 0;
            return;
        }
        if (!read_place(session, 2, c) || c.id == a.id || c.id == b.id || c.match.local != 2
            || c.active == a.active || c.active == b.active) return;
        if (c.match.type == loopback && c.match.port == 2)
        {
            if (launching) last = {{a.id, b.id, c.id}, c.match, false, 0};
            return;
        }
        if (!last.pair || !same_pair || last.ids[2] != c.id || c.match.type != raw_ip) return;
        // After a 2+1 the same local player can be LOCAL in PRIVATE but
        // RAWIP in GAME. Restore only that player's own known good route.
        std::memcpy(c.active + game + 4, &last.route, sizeof(Route));
        ++last.repairs;
        if (launching) last.pair = false;
    }
}
