// In a temporary copy of this directory, use Node 24 and run
// npm install --no-save --ignore-scripts wrangler@4.177.0
// node test-worker.mjs
import {Miniflare,convertV4MiniflareOptions} from 'miniflare';
import assert from 'node:assert/strict';
const mf = new Miniflare(await convertV4MiniflareOptions({
    name: 'test', modules: true, scriptPath: 'worker.mjs', compatibilityDate: '2025-12-01',
    // Let this one local test client exercise the daily ceilings in a single run.
    d1Databases: ['DB'], ratelimits: {LIMITER: {namespace_id: '5101', simple: {limit: 60, period: 60}}}
}));
try{
 const db=await mf.getD1Database('DB');
 const address='session.tun.ply.gg:12345';
 async function api(method,letter='a',body={address},game='fh2'){
   const response = await mf.dispatchFetch('https://fh2.example.workers.dev/v1/'+game,{method,
      headers:{'Authorization':'Bearer '+letter.repeat(64),'Content-Type':'application/json'},
      body:method==='GET'?undefined:JSON.stringify(body)});
   const result=await response.json();
   if(response.status===500)throw Error('server error');
   if (result.error === 'daily_limit') {
      const delay = Number(response.headers.get('retry-after'));
      assert.ok(delay >= 1 && delay <= 86400);
   }
   console.log(method,response.status,JSON.stringify(result));return [response.status,result];
 }
 assert.deepEqual(await api('GET'),[200,{servers:[]}]);
 const cp={code:'18446744073709486079',name:"Soirée d'équipe",mode:'cp',modded:false,shareOnJoin:true};
 const bo=(method,body=cp,letter='b')=>api(method,letter,body,'bo3');
 assert.deepEqual(await bo('GET'),[200,{parties:[]}]);
 for (const bad of [{shareOnJoin:false},{shareOnJoin:undefined},{code:123456789012345},{code:'18446744073709551616'},{code:'01'},
                    {name:'a\nb'},{mode:'quick'},{modded:'1'},{extra:'private'}]) {
    assert.equal((await bo('PUT',{...cp,...bad}))[0],400);
 }
 assert.deepEqual(await bo('PUT'),[200,{ttl:270,renew:120}]);
 assert.equal((await bo('PUT',cp,'c'))[0],409);
 await bo('DELETE',cp,'c');
 const listing=await bo('GET');
 const id=listing[1].parties[0].id;
 assert.match(id,/^[a-f0-9]{32}$/);
 const publicRow={id,name:cp.name,mode:cp.mode,modded:false};
 assert.deepEqual(listing,[200,{parties:[publicRow]}]);
 const join=()=>api('GET','a',{},'bo3/join/'+id);
 assert.deepEqual(await join(),[200,{code:cp.code}]);
 assert.deepEqual(await api('GET'),[200,{servers:[]}]);
 for(const mode of ['mp','zm','other']){
    const changed={...cp,mode,modded:true};
    assert.equal((await bo('PUT',changed))[0],200);
    assert.deepEqual((await bo('GET'))[1],{parties:[{...publicRow,mode,modded:true}]});
 }
 await db.prepare('UPDATE bo3_rooms SET expires=0').run();
 assert.equal((await join())[0],404);
 assert.deepEqual((await bo('GET'))[1],{parties:[]});
 assert.equal((await api('PUT','a',{address:'localhost:5101'}))[0],400);
 assert.deepEqual(await api('PUT'),[200,{ttl:270, renew:120}]);
 assert.equal((await api('PUT'))[0],200);
 assert.equal((await api('PUT','b'))[0],409);
 await api('DELETE','b');
 assert.deepEqual((await api('GET'))[1],{servers:[address]});
 await api('DELETE');
 assert.deepEqual((await api('GET'))[1],{servers:[]});
 assert.equal((await api('PUT'))[0],200);
 await db.prepare('UPDATE rooms SET expires=0').run();
 assert.deepEqual((await api('GET'))[1],{servers:[]});
 assert.equal((await api('PUT','b'))[0],200);
 await db.prepare('DELETE FROM rooms').run();
 for (let i=0; i<32; ++i) {
    await db.prepare('INSERT INTO rooms VALUES(?, ?, ?)').bind(
        'test'+i+'.ply.gg:12345','test',Math.floor(Date.now()/1000)+100).run();
 }
 assert.equal((await api('PUT'))[0],409);
 assert.equal((await bo('PUT'))[0],409);
 await db.prepare("DELETE FROM rooms WHERE address='test0.ply.gg:12345'").run();
 const last=await Promise.all([bo('PUT'),api('PUT')]);
 assert.deepEqual(last.map(r=>r[0]).sort(),[200,409]);
 await bo('DELETE',{code:cp.code});
 assert.equal((await api('PUT','a',{address:'bad.ply.gg:65536'}))[0],400);
 await db.prepare('DELETE FROM rooms').run();
 // Simulate the UTC rollover and then two clients competing for the last slot.
 await db.prepare('UPDATE daily_budget SET day=day-1, used=99999').run();
 assert.equal((await api('PUT'))[0],200);
 assert.deepEqual(await api('GET'),[200,{servers:[address]}]);
 assert.equal((await db.prepare('SELECT SUM(used) AS n FROM daily_budget').first()).n,2);
 await db.prepare("UPDATE daily_budget SET used=23999 WHERE method='PUT'").run();
 const pair = await Promise.all([api('PUT'),bo('PUT')]);
 assert.deepEqual(pair.map(r=>r[0]).sort(),[200,429]);
 assert.deepEqual(await api('PUT'),[429,{error:'daily_limit'}]);
 assert.equal((await db.prepare("SELECT used FROM daily_budget WHERE method='PUT'").first()).used,24000);
 assert.deepEqual(await api('GET'),[200,{servers:[address]}]);
 await db.prepare("UPDATE daily_budget SET used=11999 WHERE method='GET'").run();
 assert.deepEqual(await api('GET'),[200,{servers:[address]}]);
 assert.deepEqual(await api('GET'),[429,{error:'daily_limit'}]);
 assert.deepEqual(await bo('GET'),[429,{error:'daily_limit'}]);
 assert.deepEqual(await bo('PUT'),[429,{error:'daily_limit'}]);
 assert.equal((await bo('DELETE',{code:cp.code}))[0],200);
 assert.equal((await db.prepare('SELECT COUNT(*) AS n FROM bo3_rooms').first()).n,0);
 assert.equal((await db.prepare("SELECT used FROM daily_budget WHERE method='GET'").first()).used,12000);
 assert.equal((await api('DELETE'))[0],200);
 assert.equal((await db.prepare('SELECT COUNT(*) AS n FROM rooms').first()).n,0);
 console.log('Miniflare D1 OK');
}finally{await mf.dispose()}
