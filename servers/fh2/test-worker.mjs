import {Miniflare,convertV4MiniflareOptions} from 'miniflare';
import assert from 'node:assert/strict';
const mf = new Miniflare(await convertV4MiniflareOptions({
    name: 'test', modules: true, scriptPath: 'worker.mjs', compatibilityDate: '2025-12-01',
    d1Databases: ['DB'], ratelimits: {LIMITER: {namespace_id: '5101', simple: {limit: 20, period: 60}}}
}));
try{
 const db=await mf.getD1Database('DB');
 const address='session.tun.ply.gg:12345';
 async function api(method,letter='a',body={address}){
   const response = await mf.dispatchFetch('https://fh2.example.workers.dev/v1/fh2',{method,
      headers:{'Authorization':'Bearer '+letter.repeat(64),'Content-Type':'application/json'},
      body:method==='GET'?undefined:JSON.stringify(body)});
   const result=await response.json();
   if(response.status===500)throw Error('server error');
   console.log(method,response.status,JSON.stringify(result));return [response.status,result];
 }
 assert.deepEqual(await api('GET'),[200,{servers:[]}]);
 assert.equal((await api('PUT','a',{address:'localhost:5101'}))[0],400);
 assert.equal((await api('PUT'))[0],200);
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
 assert.equal((await api('PUT','a',{address:'bad.ply.gg:65536'}))[0],400);
 console.log('Miniflare D1 OK');
}finally{await mf.dispose()}
