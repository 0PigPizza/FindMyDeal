const test=require('node:test'),assert=require('node:assert/strict'),express=require('express');
const settings=require('../dataset-settings');
test('dataset deletion validates fields and pauses the monitor until deletion finishes',async()=>{
 const calls=[],app=express();app.use(express.json());
 settings.routes(app,{pool:{query:async sql=>calls.push(sql)},imageStorage:{deleteAll:async()=>calls.push('delete images')},getWorker:()=>({pause:async()=>calls.push('pause'),resume:()=>calls.push('resume')})});
 const server=app.listen(0,'127.0.0.1');await new Promise(resolve=>server.once('listening',resolve));
 const url=`http://127.0.0.1:${server.address().port}`;
 try{
  assert.equal((await fetch(url+'/api/dataset-fields/invalid',{method:'DELETE'})).status,400);assert.deepEqual(calls,[]);
  assert.equal((await fetch(url+'/api/dataset-fields/images',{method:'DELETE'})).status,200);assert.deepEqual(calls,['pause','delete images',"UPDATE deals SET ebay_summary_signature=NULL,ebay_details_checked=NULL WHERE source='ebay'",'resume']);
  calls.length=0;assert.equal((await fetch(url+'/api/dataset-fields/descriptions',{method:'DELETE'})).status,200);assert.deepEqual(calls,['pause','UPDATE deals SET description=NULL,ebay_summary_signature=NULL,ebay_details_checked=NULL','resume']);
  assert.equal((await fetch(url+'/api/dataset-settings',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({images:'false',descriptions:true})})).status,400);
 }finally{await new Promise(resolve=>server.close(resolve));}
});
test('remote deletion failures keep image references and resume monitoring',async()=>{
 const calls=[],app=express();settings.routes(app,{pool:{query:async()=>{}},imageStorage:{deleteAll:async()=>{throw Error('share offline');}},getWorker:()=>({pause:async()=>calls.push('pause'),resume:()=>calls.push('resume')})});const server=app.listen(0,'127.0.0.1');await new Promise(resolve=>server.once('listening',resolve));try{const res=await fetch(`http://127.0.0.1:${server.address().port}/api/dataset-fields/images`,{method:'DELETE'});assert.equal(res.status,503);assert.match((await res.json()).error,/share offline/);assert.deepEqual(calls,['pause','resume']);}finally{await new Promise(resolve=>server.close(resolve));}
});
