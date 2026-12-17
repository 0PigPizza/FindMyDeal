const fs=require('fs'),path=require('path');
const file=path.join(__dirname,'.data','dataset-settings.json');
function read(){try{const value=JSON.parse(fs.readFileSync(file,'utf8'));return {images:value.images!==false,descriptions:value.descriptions!==false,locations:value.locations!==false};}catch{return {images:true,descriptions:true,locations:true};}}
function write(value){fs.mkdirSync(path.dirname(file),{recursive:true,mode:0o700});const tmp=file+'.tmp';fs.writeFileSync(tmp,JSON.stringify(value),{mode:0o600});fs.renameSync(tmp,file);}
function routes(app,{pool,imageStorage,getWorker}){
 let busy=false;
 async function exclusive(res,action){if(busy)return res.status(409).json({error:'Another dataset operation is in progress.'});busy=true;const worker=getWorker();try{await worker.pause();await action();res.json({ok:true});}catch(e){res.status(503).json({error:e.message||'Dataset operation failed.'});}finally{worker.resume();busy=false;}}
 app.get('/api/dataset-settings',(_req,res)=>res.json(read()));
 app.put('/api/dataset-settings',(req,res)=>{const {images,descriptions,locations}=req.body||{};if(typeof images!=='boolean'||typeof descriptions!=='boolean'||typeof locations!=='boolean')return res.status(400).json({error:'Invalid dataset settings.'});return exclusive(res,async()=>{const old=read();if((images&&!old.images)||(descriptions&&!old.descriptions)||(locations&&!old.locations))await pool.query("UPDATE deals SET ebay_summary_signature=NULL,ebay_details_checked=NULL WHERE source='ebay'");write({images,descriptions,locations});});});
 app.delete('/api/dataset-fields/:field',(req,res)=>{if(!['images','descriptions','locations'].includes(req.params.field))return res.status(400).json({error:'Invalid dataset field.'});return exclusive(res,async()=>{if(req.params.field==='images'){await imageStorage.deleteAll();await pool.query("UPDATE deals SET ebay_summary_signature=NULL,ebay_details_checked=NULL WHERE source='ebay'");}else if(req.params.field==='locations')await pool.query('UPDATE deals SET listing_location=NULL,ebay_summary_signature=NULL,ebay_details_checked=NULL');else await pool.query('UPDATE deals SET description=NULL,ebay_summary_signature=NULL,ebay_details_checked=NULL');});});
}
module.exports={read,write,routes};
