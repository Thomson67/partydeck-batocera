// The directory stores public playit tunnel addresses, never player or playit credentials.
// All game traffic and status requests stay between Horizon Connect and the players.
const renew = 120;
const ttl = 2 * renew + 30;
const daily = {GET: 12000, PUT: 24000};
const daySeconds = 86400;
const exhausted = new Map();
let initialized = false;
const schema = `CREATE TABLE IF NOT EXISTS rooms (
    address TEXT PRIMARY KEY, owner TEXT NOT NULL, expires INTEGER NOT NULL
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
const upsert = `INSERT INTO rooms(address, owner, expires)
    SELECT ?1, ?2, ?3 WHERE EXISTS (SELECT 1 FROM rooms WHERE address=?1)
        OR (SELECT COUNT(*) FROM rooms) < 32
    ON CONFLICT(address) DO UPDATE SET expires=excluded.expires
        WHERE rooms.owner=excluded.owner`;
const tunnel = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+ply\.gg:([1-9][0-9]{0,4})$/;

function reply(payload, status = 200, headers = {}) {
    return Response.json(payload, {status, headers: {'cache-control': 'no-store', ...headers}});
}

async function initialize(db) {
    if (initialized) return;
    await db.batch([db.prepare(schema), db.prepare(budgetSchema)]);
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

async function parseAddress(request) {
    if (!request.body || !request.headers.get('content-type')?.startsWith('application/json')) return;
    const reader = request.body.getReader();
    const decoder = new TextDecoder();
    let raw = '';
    for (;;) {
        const {value, done} = await reader.read();
        if (done) break;
        if (value.length + raw.length > 256) {
            await reader.cancel();
            return;
        }
        raw += decoder.decode(value);
    }
    try {
        const {address} = JSON.parse(raw);
        if (typeof address !== 'string' || address.length > 120) return;
        const match = tunnel.exec(address);
        if (match && Number(match[1]) <= 65535) return address;
    } catch { /* Invalid JSON. */ }
}

export default {
    async fetch(request, env) {
        const {pathname} = new URL(request.url);
        if (pathname !== '/v1/fh2') return reply({}, 404);
        const method = request.method;
        if (!['GET', 'PUT', 'DELETE'].includes(method)) return reply({}, 405);
        const key = request.headers.get('cf-connecting-ip') || 'local';
        if (!(await env.LIMITER.limit({key})).success) return reply({}, 429, {'retry-after': '60'});
        const db = env.DB;
        const now = Math.floor(Date.now() / 1000);
        if (method === 'GET') {
            await initialize(db);
            if (!await admit(db, method, now)) return pauseUntilTomorrow(now);
            const {results} = await db.prepare(
                'SELECT address FROM rooms WHERE expires > ? ORDER BY address LIMIT 32'
            ).bind(now).all();
            return reply({servers: results.map(row => row.address)});
        }
        // A random per-session lease only controls renewal/deletion, never access to the game.
        const token = request.headers.get('authorization');
        if (!/^Bearer [0-9a-f]{64}$/.test(token)) return reply({}, 401);
        const address = await parseAddress(request);
        if (!address) return reply({}, 400);
        const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token));
        const owner = Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2, '0')).join('');
        await initialize(db);
        // A host can still withdraw after the daily publication budget runs out.
        if (method === 'DELETE') {
            await db.prepare('DELETE FROM rooms WHERE address=? AND owner=?').bind(address, owner).run();
            return reply({});
        }
        if (!await admit(db, method, now)) return pauseUntilTomorrow(now);
        const [, result] = await db.batch([
            db.prepare('DELETE FROM rooms WHERE expires<=?').bind(now),
            db.prepare(upsert).bind(address, owner, now + ttl)
        ]);
        if (!result.meta.changes) return reply({}, 409);
        return reply({ttl, renew});
    },

    async scheduled(_event, env) {
        await initialize(env.DB);
        await env.DB.prepare('DELETE FROM rooms WHERE expires<=?').bind(Math.floor(Date.now()/1000)).run();
    }
};
