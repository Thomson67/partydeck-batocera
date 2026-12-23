// c++ -std=c++20 tests/check_bo3_trio.cpp -o check_bo3_trio
// Synthetic GAME, signed-in controllers and ActiveClient records only.
#include <atomic>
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
std::atomic<bool> pd_compact{false};
namespace game { bool Com_IsRunningUILevel() { return true; } }
bool lobby_enrollment_api_matches() { return true; }
constexpr int lobby_network_lan = 1, lobby_get_network_mode_bytes = 0;
int network = lobby_network_lan;
int network_mode() { return network; }
const size_t lobby_get_network_mode_rva = reinterpret_cast<size_t>(&network_mode);
constexpr size_t cgs_flags = 0, cgs_local_client_num = 4, cgs_ui_context_index = 12;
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
unsigned members = 7, private_mask = 7;
int party;
void* session(int type) { return type ? static_cast<void*>(lobby) : &party; }
void* client(void* room, uint64_t who) {
    for (int i=0; i<3; ++i)
        if (who == ids[i] && ((room == lobby ? members : private_mask) & (1u<<i))) return active[i];
    return nullptr;
}
const size_t lobby_get_client_by_xuid_rva = reinterpret_cast<size_t>(&client);
bool is_host(int) { return hosting; }
const size_t live_user_get_xuid_rva = reinterpret_cast<size_t>(&id);
const size_t lobby_get_session_rva = reinterpret_cast<size_t>(&session);
const size_t lobby_host_is_host_rva = reinterpret_cast<size_t>(&is_host);

#include "../plugins/BO3/lan/reprise.inl"

uint64_t* row(int i) {
    return reinterpret_cast<uint64_t*>(lobby + session_clients_offset + i * session_client_stride);
}
void init() {
    lobby[0x40] = 1;
    for (int i = 0; i < 3; ++i) {
        pd_trio::field(i,cgs_local_client_num) = i;
        pd_trio::field(i,cgs_ui_context_index) = i;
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

    // Player 3 got server slot 0, the host got 2. First replay the old
    // pair with this permutation, then play without controller 1.
    for (int k = 0; k < 2; ++k) {
        const auto tmp = row(0)[k];
        row(0)[k] = row(2)[k];
        row(2)[k] = tmp;
    }
    pd_trio::prepare(true);
    mask = 3;
    row(0)[0] = 0;
    pd_trio::prepare(true);
    mask = 7;
    row(0)[0] = ids[2];
    std::memcpy(p, &remote, sizeof(remote));
    pd_trio::prepare(false);
    assert(!std::memcmp(p, &local, sizeof(local)));
    pd_trio::prepare(true);

    const pd_trio::Route second{0, 1, 0, 2, 1}, returning{77, 42, 0, 3, 1};
    auto* p2 = active[1] + pd_trio::game + 4;
    pd_trio::field(2,cgs_flags) = 1;
    mask = 5;
    row(1)[0] = 0;
    row(3)[0] = 14;  // A fourth user may never be moved or admitted.
    pd_trio::prepare(true);
    assert(!std::memcmp(p, &local, sizeof(local)));
    row(3)[0] = 0;
    pd_trio::prepare(true);
    assert(!std::memcmp(p, &second, sizeof(second)));
    assert(!std::memcmp(active[2]+pd_trio::info+4, &local, sizeof(local)));
    assert(pd_compact.load() && pd_trio::field(1,cgs_controller_index) == 2);
    assert(pd_trio::field(1,cgs_flags) == 1 && pd_trio::field(2,cgs_flags) == 0);
    pd_trio::before_activation();
    pd_trio::prepare(true);
    assert(!pd_compact.load() && pd_trio::field(1,cgs_controller_index) == 1);
    assert(pd_trio::field(2,cgs_flags) == 1 && pd_trio::field(1,cgs_flags) == 0);
    assert(pd_trio::unpacking());
    mask = 1;
    members = 5;
    pd_trio::field(2,cgs_flags) = 0;
    private_mask = 3;
    pd_trio::prepare(false);
    assert(pd_trio::field(2,cgs_flags) == 0 && pd_trio::unpacking());
    private_mask = 7;
    network = 2;
    pd_trio::prepare(false);
    network = lobby_network_lan;
    assert(pd_trio::field(2,cgs_flags) == 0);
    ids[2]++;
    pd_trio::prepare(false);
    ids[2]--;
    assert(pd_trio::field(2,cgs_flags) == 0);
    members = 3;
    pd_trio::prepare(false);
    members = 5;
    assert(pd_trio::field(2,cgs_flags) == 0);
    pd_trio::prepare(false);
    assert(pd_trio::field(2,cgs_flags) == 1 && pd_trio::field(1,cgs_flags) == 1);
    assert(!pd_trio::unpacking());
    members = mask = 7;
    row(1)[0] = ids[1];
    std::memcpy(p2, &returning, sizeof(returning));
    ids[1]++;
    pd_trio::prepare(false);
    assert(!std::memcmp(p2, &returning, sizeof(returning)));
    assert(!std::memcmp(p, &second, sizeof(second)));
    ids[1]--;
    pd_trio::prepare(false);
    assert(!std::memcmp(p2, &second, sizeof(second)));
    assert(!std::memcmp(p, &local, sizeof(local)));
    assert(!std::memcmp(active[1]+pd_trio::info+4, &second, sizeof(second)));

    // No map transition between B and A. A single missing GAME row is
    // enough to arm a local repair, but cannot move the second screen.
    pd_trio::prepare(true);
    row(1)[0] = 0;
    pd_trio::prepare(false);
    assert(!pd_compact.load() && pd_trio::field(2,cgs_controller_index) == 2);
    row(1)[0] = ids[1];
    std::memcpy(p2, &returning, sizeof(returning));
    pd_trio::prepare(false);
    assert(!std::memcmp(p2, &second, sizeof(second)));

    // A native frontend wipe can occur on *any* of the three layouts.
    for (unsigned present : {7u, 3u, 5u, 7u}) {
        members = mask = present;
        for (int i=1; i<=2; ++i) {
            row(2-i)[0] = (present & (1u<<i)) ? ids[i] : 0;
            pd_trio::field(i,cgs_flags) = (present >> i) & 1;
        }
        pd_trio::before_activation();
        pd_trio::prepare(true);
        assert(pd_trio::unpacking());
        pd_trio::before_activation();
        pd_trio::prepare(true);
        mask = 1;
        pd_trio::field(1,cgs_flags) = pd_trio::field(2,cgs_flags) = 0;
        pd_trio::prepare(false);
        assert(pd_trio::field(1,cgs_flags)==1 && pd_trio::field(2,cgs_flags)==1);
        assert(!pd_trio::unpacking());
        mask = members = 7;
        row(1)[0] = ids[1]; row(0)[0] = ids[2];
        pd_trio::prepare(false);
    }
}
