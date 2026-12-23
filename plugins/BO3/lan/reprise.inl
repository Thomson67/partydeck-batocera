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

    // The server can assign any row to the host. Resolve a row by the
    // signed-in user's ID, never by its position in either lobby list.
    bool read_party(size_t session, Place (&pads)[3], unsigned& members)
    {
        const auto get_id = reinterpret_cast<uint64_t (*)(int)>(base() + live_user_get_xuid_rva);
        for (int i = 0; i < 4; ++i)
        {
            const auto row = session + session_clients_offset + i * session_client_stride;
            const auto* client = reinterpret_cast<const uint64_t*>(row);
            if (!readable(client, 16)) return false;
            if (!client[0]) continue;
            int pad = -1;
            for (int j = 0; j < 3; ++j)
            {
                if (!controller_seated(j) || get_id(j) != client[0]) continue;
                if (pad != -1) return false;
                pad = j;
            }
            if (pad < 0 || pads[pad].id || !client[1]) return false;
            auto* p = reinterpret_cast<uint8_t*>(client[1]);
            if (!readable(p, game + 20) || *reinterpret_cast<const uint64_t*>(p + 0x410) != client[0]
                || p[info] != 1 || p[game] != 1) return false;
            Place& out = pads[pad];
            out.id = client[0];
            out.active = p;
            std::memcpy(&out.party, p + info + 4, sizeof(Route));
            std::memcpy(&out.match, p + game + 4, sizeof(Route));
            if (out.party.type != loopback || out.party.port != pad || out.party.local != pad) return false;
            members |= 1u << pad;
        }
        return members == 7 || members == 3 || members == 5;
    }

    bool local(const Route& r, int index)
    {
        return r.type == loopback && r.local == index && r.port == index;
    }

    struct Previous
    {
        uint64_t ids[3]{};
        Route routes[3]{};
        int absent = 0;
        int repairs = 0;
    };

    // Only the two secondary controllers move. The engine owns client
    // numbers, network IDs and the rest of each ClientGameState.
    int& field(int i, size_t offset)
    {
        return *reinterpret_cast<int*>(base() + signin_new_base + size_t(i) * signin_stride + offset);
    }

    bool swap_seats(int from, int to)
    {
        if (field(from, cgs_controller_index) != 2 || field(to, cgs_controller_index) != 1
            || field(from, cgs_local_client_num) != from || field(to, cgs_local_client_num) != to
            || field(from, cgs_network_id) != from || field(to, cgs_network_id) != to) return false;
        const auto swap_field = [&](size_t offset) {
            const int tmp = field(from, offset);
            field(from, offset) = field(to, offset);
            field(to, offset) = tmp;
        };
        swap_field(cgs_controller_index);
        swap_field(cgs_ui_context_index);
        swap_field(cgs_flags);
        return true;
    }

    // SetAllUsedActive runs again as the engine leaves the map. Undo only
    // our own mapping if the engine has not already restored it.
    static unsigned playing = 0, returning = 0;
    static bool ending = false;
    static unsigned restore_ticks = 0;
    static Previous last{};
    // The guest cleanup runs on the same thread, sometimes before
    // SetAllUsedActive. A screen being unpacked is not a departure.
    bool unpacking()
    {
        return playing != 0 || restore_ticks != 0;
    }
    void before_activation()
    {
        returning = playing;
        playing = 0;
        ending = returning != 0;
        restore_ticks = ending ? 180 : 0;
        if (pd_compact.load() && signin_relocated) swap_seats(1, 2);
        pd_compact.store(false);
    }

    // The frontend may clear the used bits as it rebuilds the two
    // secondary records. Only restore the bits for the same local trio
    // still in PRIVATE, with the same local players still in GAME.
    void restore_frontend()
    {
        --restore_ticks;
        if ((seat_bits() & 7) == 7) return;
        if (!controller_seated(0) || !lobby_enrollment_api_matches()
            || !engine_bytes_match(lobby_host_is_host_rva, lobby_host_is_host_bytes)
            || !engine_bytes_match(lobby_get_network_mode_rva, lobby_get_network_mode_bytes)
            || reinterpret_cast<int (*)()>(base() + lobby_get_network_mode_rva)() != lobby_network_lan)
            return;
        const auto host = reinterpret_cast<bool (*)(int)>(base() + lobby_host_is_host_rva);
        const auto session = reinterpret_cast<void* (*)(int)>(base() + lobby_get_session_rva);
        const auto client = reinterpret_cast<void* (*)(void*, uint64_t)>(base() + lobby_get_client_by_xuid_rva);
        const auto get_id = reinterpret_cast<uint64_t (*)(int)>(base() + live_user_get_xuid_rva);
        if (!host(0) || !host(game_lobby_type)) return;
        auto* party = session(0);
        auto* match = session(game_lobby_type);
        if (!party || !match || party == match) return;
        for (int i = 0; i < 3; ++i)
        {
            const auto id = last.ids[i];
            if (!id || id != get_id(i) || !client(party, id)
                || bool(client(match, id)) != bool(returning & (1u << i))
                || field(i, cgs_controller_index) != i || field(i, cgs_network_id) != i
                || field(i, cgs_local_client_num) != i) return;
        }
        field(1, cgs_flags) |= 1;
        field(2, cgs_flags) |= 1;
        restore_ticks = 0;
    }

    void prepare(bool launching)
    {
        if (launching && ending) { ending = false; return; }
        if (!signin_relocated || !raise_local_client_count
            || (!launching && (!last.ids[0] || !game::Com_IsRunningUILevel()))) return;
        if (!launching && restore_ticks) restore_frontend();
        const auto seats = seat_bits();
        if (!launching && seats != 7) return;
        if ((seats != 3 && seats != 5 && seats != 7) || !lobby_enrollment_api_matches()
            || !engine_bytes_match(lobby_get_network_mode_rva, lobby_get_network_mode_bytes)
            || reinterpret_cast<int (*)()>(base() + lobby_get_network_mode_rva)() != lobby_network_lan
            || !engine_bytes_match(lobby_host_is_host_rva, lobby_host_is_host_bytes)
            || !reinterpret_cast<bool (*)(int)>(base() + lobby_host_is_host_rva)(game_lobby_type))
            return;
        const auto session = base() + lobby_pool_rva + game_lobby_index * lobby_pool_stride;
        const auto host = reinterpret_cast<void* (*)(int)>(base() + lobby_get_session_rva);
        if (reinterpret_cast<size_t>(host(game_lobby_type)) != session
            || !*reinterpret_cast<const uint32_t*>(session + 0x40)) return;

        Place pads[3]{};
        unsigned members = 0;
        if (!read_party(session, pads, members) || !local(pads[0].match, 0)) return;
        for (int i = 0; i < 3; ++i)
        {
            if (!(seats & (1u << i))) continue;
            const auto seat = base() + signin_new_base + size_t(i) * signin_stride;
            const int owner = members == 5 && seats == 3 && i == 1 ? 2 : i;
            if (*reinterpret_cast<const int*>(seat + cgs_controller_index) != owner
                || *reinterpret_cast<const int*>(seat + cgs_network_id) != i) return;
        }
        if (members != 7)
        {
            if (launching && seats != members && !(members == 5 && seats == 3)) return;
            const int other = members == 5 ? 2 : 1;
            auto& guest = pads[other];
            if (pads[0].id != last.ids[0] || guest.id != last.ids[other]
                || (!local(guest.match, other) && !local(guest.match, 1))) return;
            last.absent = 3 - other;
            last.repairs = 0;
            if (!launching) return;
            // The mod signs out P2 and may leave used seats 0,2. A
            // two-screen game only activates local clients 0 and 1.
            if (other == 2 && seats == 5)
            {
                pd_compact.store(true);
                if (!swap_seats(2, 1))
                {
                    pd_compact.store(false);
                    return;
                }
            }
            playing = members;
            // Keep the remaining player's identity, controller and PRIVATE
            // route intact. Only GAME needs the second screen's endpoint.
            if (other == 2 && local(guest.match, 2))
            {
                Route compact = guest.match;
                compact.port = compact.local = 1;
                std::memcpy(guest.active + game + 4, &compact, sizeof(Route));
            }
            return;
        }
        if (seats != 7) return;
        if (!local(pads[1].match, 1) || !local(pads[2].match, 2))
        {
            if (!last.absent || (!launching && last.repairs >= 2)) return;
            // B followed by A in the same frontend may also recreate a
            // local GAME route as RAWIP. Require all three saved identities.
            for (int i = 0; i < 3; ++i)
            {
                if (pads[i].id != last.ids[i]) return;
                const auto& r = pads[i].match;
                if (local(r, i)) continue;
                if (i == last.absent && r.type == raw_ip && r.local == i) continue;
                if (last.absent == 1 && i == 2 && local(r, 1)) continue;
                return;
            }
            for (int i = 1; i < 3; ++i)
                if (!local(pads[i].match, i))
                    std::memcpy(pads[i].active + game + 4, &last.routes[i], sizeof(Route));
            ++last.repairs;
        }
        else if (launching)
        {
            for (int i = 0; i < 3; ++i)
            {
                last.ids[i] = pads[i].id;
                last.routes[i] = pads[i].match;
            }
        }
        if (launching)
        {
            playing = members;
            last.absent = 0;
        }
    }
}
