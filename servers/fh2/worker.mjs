// Only public listings. BOIII handles presence and joining through its own social service.
const renew = 120;
const ttl = 2 * renew + 30;
const daily = {GET: 12000, PUT: 24000};
const daySeconds = 86400;
const exhausted = new Map();
let initialized = false;
const schema = `CREATE TABLE IF NOT EXISTS rooms (
    address TEXT PRIMARY KEY, owner TEXT NOT NULL, expires INTEGER NOT NULL
) WITHOUT ROWID`;
const bo3Schema = `CREATE TABLE IF NOT EXISTS bo3_rooms (
    code TEXT PRIMARY KEY, id TEXT NOT NULL, name TEXT NOT NULL, mode TEXT NOT NULL,
    modded INTEGER NOT NULL, owner TEXT NOT NULL, expires INTEGER NOT NULL
) WITHOUT ROWID`;
const budgetSchema = `CREATE TABLE IF NOT EXISTS daily_budget (
    method TEXT PRIMARY KEY, day INTEGER NOT NULL, used INTEGER NOT NULL
) WITHOUT ROWID`;
// A single conditional write on the D1 primary grants a slot across all regions.
// No read/modify/write race. A rejected request cannot increment the counter.
const reserve = `INSERT INTO daily_budget(method, day, used) VALUES (?1, ?2, 1)
    ON CONFLICT(method) DO UPDATE SET day=excluded.day,
        used=CASE WHEN day < excluded.day THEN 1 ELSE used+1 END
    WHERE day < excluded.day OR (day=excluded.day AND used < ?3)`;
const space = '((SELECT COUNT(*) FROM rooms) + (SELECT COUNT(*) FROM bo3_rooms)) < 32';
const upsert = `INSERT INTO rooms(address, owner, expires)
    SELECT ?1, ?2, ?3 WHERE EXISTS (SELECT 1 FROM rooms WHERE address=?1)
        OR ${space}
    ON CONFLICT(address) DO UPDATE SET expires=excluded.expires
        WHERE rooms.owner=excluded.owner`;
const bo3Upsert = `INSERT INTO bo3_rooms(code, name, mode, modded, owner, expires, id)
    SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7 WHERE EXISTS (SELECT 1 FROM bo3_rooms WHERE code=?1)
        OR ${space}
    ON CONFLICT(code) DO UPDATE SET name=excluded.name, mode=excluded.mode,
        modded=excluded.modded, expires=excluded.expires WHERE bo3_rooms.owner=excluded.owner`;
function purge(db, now) {
    return ['rooms', 'bo3_rooms'].map(table => db.prepare('DELETE FROM '+table+' WHERE expires<=?').bind(now));
}
const tunnel = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+ply\.gg:([1-9][0-9]{0,4})$/;

function reply(payload, status = 200, headers = {}) {
    return Response.json(payload, {status, headers: {'cache-control': 'no-store', ...headers}});
}

async function initialize(db) {
    if (initialized) return;
    await db.batch([db.prepare(schema), db.prepare(budgetSchema), db.prepare(bo3Schema)]);
    initialized = true;
}

async function admit(db, method, now) {
    const day = Math.floor(now / daySeconds);
    if (exhausted.get(method) === day) return false;
    const result = await db.prepare(reserve).bind(method, day, daily[method]).run();
    if (result.meta.changes === 1) return true;
    exhausted.set(method, day);
    return false;
}

function pauseUntilTomorrow(now) {
    return reply({error: 'daily_limit'}, 429, {'retry-after': String(daySeconds - now % daySeconds)});
}

async function parseListing(request, bo3) {
    if (!request.body || !request.headers.get('content-type')?.startsWith('application/json')) return;
    const reader = request.body.getReader();
    const decoder = new TextDecoder('utf-8', {fatal:true});
    let bytes = 0;
    let raw = '';
    for (;;) {
        const {value, done} = await reader.read();
        if (done) break;
        bytes += value.length;
        if (bytes > (bo3 ? 640 : 256)) {
            await reader.cancel();
            return;
        }
        try { raw += decoder.decode(value, {stream:true}); } catch { return; }
    }
    try {
        const row = JSON.parse(raw + decoder.decode());
        if (bo3) {
            const {code, mode, name, modded} = row;
            // Keep the 64-bit BOIII friend code as text everywhere, including D1.
            if (typeof code !== 'string' || !/^[1-9][0-9]{9,19}$/.test(code)
                || BigInt(code) < 4294967296n || BigInt(code) >= 0xffffffffffff0000n) return;
            if (request.method === 'DELETE') return {code};
            if (row.shareOnJoin !== true || !['mp','zm','cp','other'].includes(mode) || typeof modded !== 'boolean'
                || typeof name !== 'string' || !/^[\p{L}\p{N}_ .,'’!?#&()+-]{1,32}$/u.test(name)
                || name.trim() !== name || Object.keys(row).length !== 5) return;
            return {code, name, mode, modded};
        }
        const {address} = row;
        if (typeof address !== 'string' || address.length > 120) return;
        const match = tunnel.exec(address);
        if (match && Number(match[1]) <= 65535) return address;
    } catch { /* Invalid JSON. */ }
}

export default {
    async fetch(request, env) {
        const {pathname} = new URL(request.url);
        const bo3 = pathname === '/v1/bo3';
        const join = /^\/v1\/bo3\/join\/([0-9a-f]{32})$/.exec(pathname);
        if (!bo3 && !join && pathname !== '/v1/fh2') return reply({}, 404);
        const method = request.method;
        if (join && method !== 'GET') return reply({}, 405);
        if (!['GET', 'PUT', 'DELETE'].includes(method)) return reply({}, 405);
        const key = request.headers.get('cf-connecting-ip') || 'local';
        if (!(await env.LIMITER.limit({key})).success) return reply({}, 429, {'retry-after': '60'});
        const db = env.DB;
        const now = Math.floor(Date.now() / 1000);
        if (method === 'GET') {
            await initialize(db);
            if (!await admit(db, method, now)) return pauseUntilTomorrow(now);
            if (join) {
                const row = await db.prepare(
                    'SELECT code FROM bo3_rooms WHERE id=? AND expires>?'
                ).bind(join[1], now).first();
                return row ? reply({code:row.code}) : reply({}, 404);
            }
            if (bo3) {
                const {results} = await db.prepare(
                    'SELECT id, name, mode, modded FROM bo3_rooms WHERE expires > ? ORDER BY name, id LIMIT 32'
                ).bind(now).all();
                return reply({parties: results.map(row => ({...row, modded: !!row.modded}))});
            }
            const {results} = await db.prepare(
                'SELECT address FROM rooms WHERE expires > ? ORDER BY address LIMIT 32'
            ).bind(now).all();
            return reply({servers: results.map(row => row.address)});
        }
        // A random per-session lease only controls renewal/deletion, never access to the game.
        const token = request.headers.get('authorization');
        if (!/^Bearer [0-9a-f]{64}$/.test(token)) return reply({}, 401);
        const item = await parseListing(request, bo3);
        if (!item) return reply({}, 400);
        const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token));
        const owner = Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2, '0')).join('');
        await initialize(db);
        // A host can still withdraw after the daily publication budget runs out.
        if (method === 'DELETE') {
            if (bo3) await db.prepare('DELETE FROM bo3_rooms WHERE code=? AND owner=?').bind(item.code, owner).run();
            else await db.prepare('DELETE FROM rooms WHERE address=? AND owner=?').bind(item, owner).run();
            return reply({});
        }
        if (!await admit(db, method, now)) return pauseUntilTomorrow(now);
        const write = bo3
            ? db.prepare(bo3Upsert).bind(item.code, item.name, item.mode, Number(item.modded), owner, now+ttl,
                                        crypto.randomUUID().replaceAll('-', ''))
            : db.prepare(upsert).bind(item, owner, now+ttl);
        const result = (await db.batch([...purge(db, now), write])).at(-1);
        if (!result.meta.changes) return reply({}, 409);
        return reply({ttl, renew});
    },

    async scheduled(_event, env) {
        await initialize(env.DB);
        await env.DB.batch(purge(env.DB, Math.floor(Date.now()/1000)));
    }
};
