const fs=require('fs'),path=require('path'),crypto=require('crypto'),{spawn}=require('child_process');
const settingsPath=path.join(__dirname,'.data','image-storage.json');
function read(){try{return JSON.parse(fs.readFileSync(settingsPath,'utf8'));}catch{return {};}}
function validate(body,old={}){const share=String(body.share||'').trim(),username=String(body.username||'').trim(),domain=String(body.domain||'').trim();let password=body.password||((share===old.share&&username===old.username)?old.password:'')||'';if(!username)password='';if(!/^\/\/[a-zA-Z0-9._-]+\/[a-zA-Z0-9._$-]+$/.test(share)||[username,domain,password].some(v=>typeof v!=='string'||v.length>255||/[\r\n\0]/.test(v))||(username&&!password))throw Error('Enter a valid SMB share and, if required, username and password.');return {share,username,domain:username?domain:'',password};}
function save(s){fs.mkdirSync(path.dirname(settingsPath),{recursive:true,mode:0o700});const tmp=settingsPath+'.tmp';fs.writeFileSync(tmp,JSON.stringify(s),{mode:0o600});fs.renameSync(tmp,settingsPath);}
function call(operation,settings,key,data){return new Promise((resolve,reject)=>{const child=spawn('python3',[path.join(__dirname,'scripts','smb-image.py')],{stdio:['pipe','pipe','pipe']});let out='',err='';child.stdout.on('data',x=>{out+=x;if(out.length>25*1024*1024)child.kill();});child.stderr.on('data',x=>{err=(err+x).slice(-500);});child.once('error',reject);child.once('close',code=>{if(code!==0)return reject(Error(err.trim()||'SMB operation failed.'));try{resolve(JSON.parse(out));}catch{reject(Error('Invalid SMB response.'));}});child.stdin.end(JSON.stringify({operation,settings,key,data:data?.toString('base64')}));});}
function create(pool,{run=call,load=read,write=save}={}){
 let stopped=false,busy=false,timer,error=null;
 async function transfer(){
  if(stopped||busy)return 0;const settings=load();if(!settings.share)return 0;busy=true;
  try{
   const rows=await pool.query('SELECT id,thumbnail FROM deals WHERE thumbnail IS NOT NULL AND thumbnail_key IS NULL ORDER BY id LIMIT 20');let next=0,failed=false;
   async function move(){while(!stopped&&next<rows.length){const row=rows[next++];try{const hash=crypto.createHash('sha256').update(row.thumbnail).digest('hex');await run('put',settings,hash,row.thumbnail);await pool.query('UPDATE deals SET thumbnail_key=?,thumbnail=NULL WHERE id=? AND thumbnail_key IS NULL AND thumbnail=?',[hash,row.id,row.thumbnail]);}catch(e){failed=true;console.error('Image storage:',e.message);}}}
   await Promise.all(Array.from({length:Math.min(4,rows.length)},move));error=failed?'Could not move some images to the SMB share. Local images are retained.':null;return rows.length;
  }catch(e){error='Could not move images to the SMB share. Local images are retained.';console.error('Image storage:',e.message);return 0;}finally{busy=false;}
 }
 function start(){async function tick(){const count=await transfer();if(!stopped)timer=setTimeout(tick,error?30000:count?500:10000);}timer=setTimeout(tick,2000);return()=>{stopped=true;clearTimeout(timer);};}
 async function get(key){const s=load();if(!s.share)throw Error('SMB storage is not configured.');const result=await run('get',s,key);const image=Buffer.from(result.data||'','base64');if(crypto.createHash('sha256').update(image).digest('hex')!==key)throw Error('SMB image verification failed.');return image;}
 async function deleteAll(){
  if(busy)throw Error('Image transfer is in progress. Try again shortly.');
  busy=true;
  try{
   const rows=await pool.query('SELECT DISTINCT thumbnail_key FROM deals WHERE thumbnail_key IS NOT NULL');
   const settings=load();
   if(rows.length&&!settings.share)throw Error('SMB storage is not configured; remote images were not deleted.');
   for(const row of rows){await run('delete',settings,row.thumbnail_key);await pool.query('UPDATE deals SET thumbnail_key=NULL WHERE thumbnail_key=?',[row.thumbnail_key]);}
   await pool.query('UPDATE deals SET thumbnail=NULL WHERE thumbnail IS NOT NULL');
  }finally{busy=false;}
 }
 function routes(app){app.get('/api/image-storage',async(_req,res)=>{try{const settings=load(),rows=await pool.query('SELECT COUNT(thumbnail) AS local_count,COUNT(thumbnail_key) AS remote_count FROM deals');res.json({share:settings.share||'',username:settings.username||'',domain:settings.domain||'',hasPassword:!!settings.password,localCount:Number(rows[0].local_count),remoteCount:Number(rows[0].remote_count),busy,error});}catch{res.status(503).json({error:'Could not load storage settings.'});}});app.put('/api/image-storage',async(req,res)=>{if(busy)return res.status(409).json({error:'Image transfer is in progress. Try again shortly.'});busy=true;try{const previous=load(),next=validate(req.body||{},previous);if(previous.share&&previous.share!==next.share){const count=await pool.query('SELECT COUNT(*) AS count FROM deals WHERE thumbnail_key IS NOT NULL');if(Number(count[0].count)>0)return res.status(400).json({error:'The current share contains images in use. Keep the same share.'});}await run('check',next);write(next);error=null;res.json({ok:true});}catch(e){res.status(400).json({error:e.message});}finally{busy=false;}});}
 return {start,transfer,get,deleteAll,routes};
}
module.exports={create,validate,call};
