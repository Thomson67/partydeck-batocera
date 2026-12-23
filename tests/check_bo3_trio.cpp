// c++ -std=c++20 tests/check_bo3_trio.cpp -o check_bo3_trio
// Synthetic GAME, signed-in controllers and ActiveClient records only.
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <initializer_list>

namespace {
alignas(16) uint8_t lobby[1024]{}, active[3][0x520]{}, seats[96]{};
bool signin_relocated = true, raise_local_client_count = true, hosting = true;
unsigned mask = 7;
uint64_t ids[3] = {11, 12, 13};
size_t base() { return 0; }
unsigned seat_bits() { return mask; }
bool offline_lobby_ready_for_player3() { return true; }
bool controller_seated(int i) { return mask & (1u << i); }
bool readable(const void* p, size_t) { return p != nullptr; }
bool engine_bytes_match(size_t, int) { return true; }
constexpr int game_lobby_type = 1, lobby_host_is_host_bytes = 0;
constexpr size_t session_clients_offset = 0xf8, session_client_stride = 0x30;
constexpr size_t game_lobby_index = 1, lobby_pool_stride = 0;
constexpr size_t cgs_controller_index = 8, cgs_network_id = 16, signin_stride = 32;
const size_t signin_new_base = reinterpret_cast<size_t>(seats);
const size_t lobby_pool_rva = reinterpret_cast<size_t>(lobby);
uint64_t id(int i) { return ids[i]; }
void* session(int) { return lobby; }
bool is_host(int) { return hosting; }
const size_t live_user_get_xuid_rva = reinterpret_cast<size_t>(&id);
const size_t lobby_get_session_rva = reinterpret_cast<size_t>(&session);
const size_t lobby_host_is_host_rva = reinterpret_cast<size_t>(&is_host);

#include "../plugins/BO3/lan/reprise.inl"

uint64_t* row(int i) {
    return reinterpret_cast<uint64_t*>(lobby + session_clients_offset + i * session_client_stride);
}
void init() {
    for (int i = 0; i < 3; ++i) {
        row(i)[0] = ids[i];
        row(i)[1] = reinterpret_cast<uint64_t>(active[i]);
        std::memcpy(seats + signin_stride*i + cgs_controller_index, &i, 4);
        std::memcpy(seats + signin_stride*i + cgs_network_id, &i, 4);
        std::memcpy(active[i]+0x410, &ids[i], 8);
        const pd_trio::Route local{0, uint16_t(i), 0, 2, i};
        for (auto off : {pd_trio::info, pd_trio::game}) {
            active[i][off] = 1;
            std::memcpy(active[i]+off+4, &local, sizeof(local));
        }
    }
}
}

int main() {
    init();
    auto* p = active[2] + pd_trio::game + 4;
    const pd_trio::Route remote{42, 44, 0, 3, 2}, local{0, 2, 0, 2, 2};
    auto unchanged = [&] {
        pd_trio::prepare(false);
        assert(!std::memcmp(p, &remote, sizeof(remote)));
    };
    auto pair = [&] {
        mask = 3;
        row(2)[0] = 0;
        pd_trio::prepare(true);
        mask = 7;
        row(2)[0] = ids[2];
        std::memcpy(p, &remote, sizeof(remote));
    };
    pd_trio::prepare(true);
    std::memcpy(p, &remote, sizeof(remote));
    unchanged(); // no pair played
    pair();
    hosting = false; unchanged(); hosting = true;
    row(3)[0] = 16; unchanged(); row(3)[0] = 0;
    ids[2]++; unchanged(); ids[2]--;
    active[2][pd_trio::info] = 0; unchanged(); active[2][pd_trio::info] = 1;
    seats[2*signin_stride+cgs_controller_index] = 1; unchanged();
    seats[2*signin_stride+cgs_controller_index] = 2;
    pd_trio::prepare(false);
    assert(!std::memcmp(p, &local, sizeof(local)));
    pd_trio::prepare(true);
    pair();
    pd_trio::prepare(true);
    assert(!std::memcmp(p, &local, sizeof(local)));
    assert(!std::memcmp(active[2]+pd_trio::info+4, &local, sizeof(local)));
}
