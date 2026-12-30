// The directory stores public playit tunnel addresses, never player or playit credentials.
// All game traffic and status requests stay between Horizon Connect and the players.
const ttl = 150;
const schema = `CREATE TABLE IF NOT EXISTS rooms (
    address TEXT PRIMARY KEY, owner TEXT NOT NULL, expires INTEGER NOT NULL
) WITHOUT ROWID`;
const upsert = `INSERT INTO rooms(address, owner, expires)
    SELECT ?1, ?2, ?3 WHERE EXISTS (SELECT 1 FROM rooms WHERE address=?1)
        OR (SELECT COUNT(*) FROM rooms) < 32
    ON CONFLICT(address) DO UPDATE SET expires=excluded.expires
        WHERE rooms.owner=excluded.owner`;
const tunnel = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+ply\.gg:([1-9][0-9]{0,4})$/;

function reply(payload, status = 200) {
    return Response.json(payload, {status, headers: {'cache-control': 'no-store'}});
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
        if (!(await env.LIMITER.limit({key})).success) return reply({}, 429);
        const db = env.DB;
        const now = Math.floor(Date.now() / 1000);
        if (method === 'GET') {
            await db.prepare(schema).run();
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
        await db.prepare(schema).run();
        if (method === 'DELETE') {
            await db.prepare('DELETE FROM rooms WHERE address=? AND owner=?').bind(address, owner).run();
            return reply({});
        }
        const [, result] = await db.batch([
            db.prepare('DELETE FROM rooms WHERE expires<=?').bind(now),
            db.prepare(upsert).bind(address, owner, now + ttl)
        ]);
        if (!result.meta.changes) return reply({}, 409);
        return reply({ttl});
    },

    async scheduled(_event, env) {
        await env.DB.prepare(schema).run();
        await env.DB.prepare('DELETE FROM rooms WHERE expires<=?').bind(Math.floor(Date.now()/1000)).run();
    }
};
